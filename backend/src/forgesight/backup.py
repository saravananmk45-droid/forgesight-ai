"""Verified, local SQLite workspace backup and restore helpers."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

from sqlalchemy.engine import make_url

BACKUP_FORMAT = "forgesight-local-workspace"
BACKUP_VERSION = 1
MANIFEST_NAME = "manifest.json"
DATABASE_NAME = "forgesight.db"
_HASH_CHUNK_SIZE = 1024 * 1024


class BackupError(ValueError):
    """The requested backup or restore is invalid or unsupported."""


def _sha256_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while chunk := stream.read(_HASH_CHUNK_SIZE):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _sqlite_file(database_url: str) -> Path:
    try:
        url = make_url(database_url)
    except Exception as exc:
        raise BackupError("DATABASE_URL is not a valid SQLAlchemy URL") from exc
    if not url.drivername.startswith("sqlite"):
        raise BackupError(
            "Local workspace backup supports SQLite only; use pg_dump for PostgreSQL and "
            "archive STORAGE_PATH in the same maintenance window"
        )
    database = url.database
    if not database or database == ":memory:" or url.query.get("mode") == "memory":
        raise BackupError("A persistent SQLite database file is required for backup")
    if database.startswith("file:"):
        raise BackupError("SQLite URI database paths are not supported by the local backup tool")
    path = Path(database).expanduser().resolve()
    if not path.is_file():
        raise BackupError(f"SQLite database file does not exist: {path}")
    return path


def _storage_files(storage_path: Path, database_path: Path) -> list[tuple[Path, str]]:
    root = storage_path.expanduser()
    if root.is_symlink():
        raise BackupError("STORAGE_PATH must not be a symbolic link")
    if not root.exists():
        return []
    if not root.is_dir():
        raise BackupError("STORAGE_PATH must be a directory")
    root = root.resolve()
    database_path = database_path.resolve()
    sqlite_sidecars = {
        Path(f"{database_path}-journal"),
        Path(f"{database_path}-wal"),
        Path(f"{database_path}-shm"),
    }
    entries: list[tuple[Path, str]] = []
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise BackupError(f"Symbolic links are not allowed in STORAGE_PATH: {path}")
        if not path.is_file():
            continue
        resolved = path.resolve()
        if resolved == database_path or resolved in sqlite_sidecars:
            continue
        relative = path.relative_to(root).as_posix()
        entries.append((path, f"storage/{relative}"))
    return entries


def _sqlite_integrity(path: Path) -> None:
    connection: sqlite3.Connection | None = None
    try:
        connection = sqlite3.connect(path)
        result = connection.execute("PRAGMA integrity_check").fetchone()
    except sqlite3.Error as exc:
        raise BackupError("The archived SQLite database could not be opened") from exc
    finally:
        if connection is not None:
            connection.close()
    if result is None or result[0] != "ok":
        raise BackupError(f"SQLite integrity check failed: {result[0] if result else 'no result'}")


def _copy_sqlite_snapshot(source_path: Path, destination_path: Path) -> None:
    source: sqlite3.Connection | None = None
    destination: sqlite3.Connection | None = None
    try:
        source = sqlite3.connect(source_path, timeout=30)
        destination = sqlite3.connect(destination_path)
        source.backup(destination, pages=256, sleep=0.01)
        destination.commit()
    except sqlite3.Error as exc:
        raise BackupError("Could not create a consistent SQLite backup snapshot") from exc
    finally:
        if destination is not None:
            destination.close()
        if source is not None:
            source.close()
    _sqlite_integrity(destination_path)


def _manifest_for(files: list[tuple[Path, str]]) -> dict[str, Any]:
    manifest_files = []
    for path, archive_name in files:
        checksum, size = _sha256_file(path)
        manifest_files.append({"path": archive_name, "sha256": checksum, "size": size})
    return {
        "format": BACKUP_FORMAT,
        "version": BACKUP_VERSION,
        "created_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "files": manifest_files,
    }


def _ensure_output_is_safe(output_path: Path, database_path: Path, storage_path: Path) -> Path:
    output = output_path.expanduser().resolve()
    if output.exists():
        raise BackupError(f"Backup output already exists; refusing to overwrite: {output}")
    if output == database_path.resolve():
        raise BackupError("Backup output cannot replace the live SQLite database")
    storage = storage_path.expanduser().resolve()
    if output == storage or storage in output.parents:
        raise BackupError("Backup output must be outside STORAGE_PATH")
    output.parent.mkdir(parents=True, exist_ok=True)
    return output


def create_local_backup(
    database_url: str,
    storage_path: Path,
    output_path: Path,
) -> dict[str, Any]:
    """Write a consistent SQLite snapshot and storage tree into a verified ZIP."""
    database_path = _sqlite_file(database_url)
    output = _ensure_output_is_safe(output_path, database_path, storage_path)
    storage = storage_path.expanduser()
    temporary_file: Path | None = None
    try:
        with tempfile.TemporaryDirectory(prefix="forgesight-backup-") as temporary:
            stage = Path(temporary)
            database_snapshot = stage / DATABASE_NAME
            _copy_sqlite_snapshot(database_path, database_snapshot)
            staged_files: list[tuple[Path, str]] = [(database_snapshot, DATABASE_NAME)]
            for source, archive_name in _storage_files(storage, database_path):
                staged_path = stage.joinpath(*PurePosixPath(archive_name).parts)
                staged_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, staged_path)
                staged_files.append((staged_path, archive_name))
            manifest = _manifest_for(staged_files)
            descriptor, temporary_name = tempfile.mkstemp(
                prefix=f".{output.name}.", suffix=".tmp", dir=output.parent
            )
            os.close(descriptor)
            temporary_file = Path(temporary_name)
            with zipfile.ZipFile(
                temporary_file, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
            ) as archive:
                for path, archive_name in staged_files:
                    archive.write(path, archive_name)
                archive.writestr(
                    MANIFEST_NAME,
                    json.dumps(manifest, separators=(",", ":"), sort_keys=True),
                )
            verify_local_backup(temporary_file)
            if output.exists():
                raise BackupError(f"Backup output appeared during creation: {output}")
            os.rename(temporary_file, output)
            temporary_file = None
            return manifest | {"archive": str(output)}
    except (OSError, sqlite3.Error, zipfile.BadZipFile) as exc:
        raise BackupError(f"Local backup failed: {exc}") from exc
    finally:
        if temporary_file is not None:
            temporary_file.unlink(missing_ok=True)


def _safe_archive_path(name: str) -> PurePosixPath:
    if not name or "\\" in name or ":" in name:
        raise BackupError("Backup contains an unsafe file path")
    path = PurePosixPath(name)
    invalid_part = any(part in {"", ".", ".."} for part in path.parts)
    if path.is_absolute() or str(path) != name or invalid_part:
        raise BackupError("Backup contains an unsafe file path")
    if name != DATABASE_NAME and not name.startswith("storage/"):
        raise BackupError("Backup contains an unexpected file")
    return path


def _validated_manifest(
    archive: zipfile.ZipFile,
) -> tuple[dict[str, Any], dict[str, zipfile.ZipInfo]]:
    infos = archive.infolist()
    info_by_name = {info.filename: info for info in infos}
    if len(info_by_name) != len(infos) or any(info.is_dir() for info in infos):
        raise BackupError("Backup contains duplicate entries or directory records")
    manifest_info = info_by_name.get(MANIFEST_NAME)
    if manifest_info is None or manifest_info.file_size > 1_000_000:
        raise BackupError("Backup manifest is missing or too large")
    try:
        manifest = json.loads(archive.read(manifest_info))
    except (json.JSONDecodeError, UnicodeDecodeError, zipfile.BadZipFile) as exc:
        raise BackupError("Backup manifest is invalid") from exc
    if (
        not isinstance(manifest, dict)
        or manifest.get("format") != BACKUP_FORMAT
        or manifest.get("version") != BACKUP_VERSION
        or not isinstance(manifest.get("files"), list)
    ):
        raise BackupError("Backup format or version is unsupported")
    expected: dict[str, dict[str, Any]] = {}
    for item in manifest["files"]:
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            raise BackupError("Backup manifest contains an invalid file entry")
        name = item["path"]
        _safe_archive_path(name)
        digest = item.get("sha256")
        size = item.get("size")
        if (
            name in expected
            or not isinstance(digest, str)
            or len(digest) != 64
            or any(character not in "0123456789abcdef" for character in digest)
            or not isinstance(size, int)
            or isinstance(size, bool)
            or size < 0
        ):
            raise BackupError("Backup manifest contains an invalid checksum or size")
        expected[name] = item
    if DATABASE_NAME not in expected:
        raise BackupError("Backup manifest does not contain a SQLite database")
    if set(info_by_name) != set(expected) | {MANIFEST_NAME}:
        raise BackupError("Backup archive entries do not match its manifest")
    for name, item in expected.items():
        if info_by_name[name].file_size != item["size"]:
            raise BackupError(f"Backup size does not match its manifest: {name}")
    return manifest, info_by_name


def _extract_verified(
    archive: zipfile.ZipFile,
    info_by_name: dict[str, zipfile.ZipInfo],
    manifest: dict[str, Any],
    destination: Path,
) -> None:
    for item in manifest["files"]:
        name = item["path"]
        safe_path = _safe_archive_path(name)
        target = destination.joinpath(*safe_path.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        size = 0
        try:
            with archive.open(info_by_name[name], "r") as source, target.open("xb") as output:
                while chunk := source.read(_HASH_CHUNK_SIZE):
                    output.write(chunk)
                    digest.update(chunk)
                    size += len(chunk)
        except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
            raise BackupError(f"Could not extract verified backup file: {name}") from exc
        if size != item["size"] or digest.hexdigest() != item["sha256"]:
            raise BackupError(f"Backup checksum validation failed: {name}")
    _sqlite_integrity(destination / DATABASE_NAME)


def verify_local_backup(archive_path: Path) -> dict[str, Any]:
    """Validate archive structure, file checksums and SQLite integrity."""
    archive_path = archive_path.expanduser()
    try:
        with zipfile.ZipFile(archive_path, "r") as archive:
            manifest, info_by_name = _validated_manifest(archive)
            with tempfile.TemporaryDirectory(prefix="forgesight-verify-") as temporary:
                _extract_verified(archive, info_by_name, manifest, Path(temporary))
    except (OSError, zipfile.BadZipFile) as exc:
        raise BackupError(f"Could not read local backup: {exc}") from exc
    return manifest | {"archive": str(archive_path.resolve())}


def restore_local_backup(archive_path: Path, target_directory: Path) -> dict[str, Any]:
    """Restore into a new directory; existing directories are never overwritten."""
    target = target_directory.expanduser().resolve()
    if target.exists():
        raise BackupError(f"Restore target already exists; refusing to overwrite: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{target.name}.restore-", dir=target.parent))
    try:
        try:
            with zipfile.ZipFile(archive_path.expanduser(), "r") as archive:
                manifest, info_by_name = _validated_manifest(archive)
                _extract_verified(archive, info_by_name, manifest, stage)
                (stage / "storage").mkdir(exist_ok=True)
        except (OSError, zipfile.BadZipFile) as exc:
            raise BackupError(f"Could not read local backup: {exc}") from exc
        if target.exists():
            raise BackupError(f"Restore target appeared during restore: {target}")
        os.rename(stage, target)
        return manifest | {"restored_to": str(target)}
    except OSError as exc:
        raise BackupError(f"Local restore failed: {exc}") from exc
    finally:
        if stage.exists():
            shutil.rmtree(stage)
