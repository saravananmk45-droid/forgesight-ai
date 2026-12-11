"""Exercise the live Compose frontend and authenticated API with temporary smoke records."""

from __future__ import annotations

import argparse
import hashlib
import http.cookiejar
import json
import os
import struct
import urllib.error
import urllib.request
import zlib
from pathlib import Path
from typing import Any, cast
from uuid import uuid4


class SmokeFailure(RuntimeError):
    """The running deployment failed an expected smoke check."""


def _png_chunk(kind: bytes, payload: bytes) -> bytes:
    checksum = zlib.crc32(kind + payload) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", checksum)


def _smoke_png() -> bytes:
    """Generate a valid one-pixel PNG without depending on test-only image files."""
    header = struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0)
    pixel = zlib.compress(b"\x00\x50\x80\xb0\xff")
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", header)
        + _png_chunk(b"IDAT", pixel)
        + _png_chunk(b"IEND", b"")
    )


def _json_call(
    opener: urllib.request.OpenerDirector,
    base_url: str,
    path: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, Any]:
    request_headers = dict(headers or {})
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        request_headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}{path}",
        data=data,
        headers=request_headers,
        method=method,
    )
    try:
        with opener.open(request, timeout=15) as response:
            body = response.read()
            return response.status, json.loads(body) if body else None
    except urllib.error.HTTPError as exc:
        raise SmokeFailure(f"Unexpected HTTP {exc.code} for {method} {path}") from exc
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise SmokeFailure(f"Request failed for {method} {path}: {exc}") from exc


def _multipart_call(
    opener: urllib.request.OpenerDirector,
    base_url: str,
    path: str,
    fields: dict[str, str],
    file_content: bytes,
    headers: dict[str, str],
) -> tuple[int, Any]:
    boundary = f"forgesight-{uuid4().hex}"
    chunks = []
    for name, value in fields.items():
        chunks.extend(
            [
                f"--{boundary}\r\n".encode(),
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
                value.encode("utf-8"),
                b"\r\n",
            ]
        )
    chunks.extend(
        [
            f"--{boundary}\r\n".encode(),
            b'Content-Disposition: form-data; name="image"; filename="smoke.png"\r\n',
            b"Content-Type: image/png\r\n\r\n",
            file_content,
            b"\r\n",
            f"--{boundary}--\r\n".encode(),
        ]
    )
    request_headers = dict(headers)
    request_headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}{path}",
        data=b"".join(chunks),
        headers=request_headers,
        method="POST",
    )
    try:
        with opener.open(request, timeout=30) as response:
            body = response.read()
            return response.status, json.loads(body) if body else None
    except urllib.error.HTTPError as exc:
        raise SmokeFailure(f"Unexpected HTTP {exc.code} for POST {path}") from exc
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise SmokeFailure(f"Multipart request failed for POST {path}: {exc}") from exc


def _image_call(
    opener: urllib.request.OpenerDirector, base_url: str, path: str
) -> bytes:
    try:
        with opener.open(f"{base_url.rstrip('/')}{path}", timeout=30) as response:
            if response.status != 200 or response.headers.get_content_type() != "image/png":
                raise SmokeFailure("The uploaded image was not returned as a PNG")
            return cast(bytes, response.read())
    except urllib.error.HTTPError as exc:
        raise SmokeFailure(f"Could not retrieve the smoke image (HTTP {exc.code})") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise SmokeFailure(f"Image retrieval request failed: {exc}") from exc


def _verify_persisted_state(
    opener: urllib.request.OpenerDirector, api_url: str, state: dict[str, Any]
) -> None:
    asset_id = state.get("asset_id")
    inspection_id = state.get("inspection_id")
    image_sha256 = state.get("image_sha256")
    if not all(isinstance(value, str) and value for value in (asset_id, inspection_id, image_sha256)):
        raise SmokeFailure("The smoke persistence state file is invalid")

    status, assets = _json_call(opener, api_url, "/assets")
    if status != 200 or not isinstance(assets, list) or not any(
        isinstance(item, dict) and item.get("external_id") == asset_id for item in assets
    ):
        raise SmokeFailure("The smoke asset did not persist after API restart")
    status, inspection = _json_call(opener, api_url, f"/inspections/{inspection_id}")
    if (
        status != 200
        or not isinstance(inspection, dict)
        or inspection.get("image_sha256") != image_sha256
        or inspection.get("status") != "not_evaluated"
    ):
        raise SmokeFailure("The smoke inspection did not persist after API restart")
    image = _image_call(opener, api_url, f"/inspections/{inspection_id}/image")
    if hashlib.sha256(image).hexdigest() != image_sha256:
        raise SmokeFailure("The smoke media volume did not preserve the image across API restart")
    status, audit = _json_call(opener, api_url, "/audit-events?limit=500")
    if status != 200 or not isinstance(audit, list) or not any(
        isinstance(item, dict)
        and item.get("target_id") == inspection_id
        and item.get("action") == "inspection.review.inconclusive"
        for item in audit
    ):
        raise SmokeFailure("The smoke review audit event did not persist after API restart")
    revoked_session_token = state.get("revoked_session_token")
    if not isinstance(revoked_session_token, str) or not revoked_session_token:
        raise SmokeFailure("The smoke persistence state has no revoked session token")
    _check_revoked_cookie(api_url, revoked_session_token)
    print("PASS database, media, audit, and revocation persistence after restart")


def _check_revoked_cookie(api_url: str, session_token: str) -> None:
    replay = urllib.request.Request(
        f"{api_url}/auth/session",
        headers={"Cookie": f"forgesight_session={session_token}"},
    )
    try:
        with urllib.request.urlopen(replay, timeout=15):
            raise SmokeFailure("A revoked session cookie was accepted after logout")
    except urllib.error.HTTPError as exc:
        if exc.code != 401:
            raise SmokeFailure(f"Revoked-cookie replay returned unexpected HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise SmokeFailure(f"Revoked-cookie replay request failed: {exc}") from exc


def _logout_and_check_revocation(
    opener: urllib.request.OpenerDirector,
    api_url: str,
    session_token: str,
    csrf_headers: dict[str, str],
) -> None:
    status, logout = _json_call(
        opener, api_url, "/auth/logout", method="POST", headers=csrf_headers
    )
    if status != 200 or not isinstance(logout, dict) or logout.get("status") != "logged_out":
        raise SmokeFailure("Logout did not complete")
    _check_revoked_cookie(api_url, session_token)
    print("PASS logout and revoked-cookie rejection")


def run(
    base_url: str,
    api_key: str,
    *,
    check_frontend: bool = True,
    state_file: Path | None = None,
    persisted_state: dict[str, Any] | None = None,
) -> None:
    api_url = f"{base_url.rstrip('/')}/api/v1"
    cookies = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookies))

    if check_frontend:
        try:
            with opener.open(f"{base_url.rstrip('/')}/", timeout=15) as response:
                html = response.read().decode("utf-8", errors="replace")
                if response.status != 200 or '<div id="root"></div>' not in html:
                    raise SmokeFailure(
                        "The Nginx-served frontend did not return its application shell"
                    )
        except (urllib.error.URLError, TimeoutError) as exc:
            raise SmokeFailure(f"Frontend request failed: {exc}") from exc
        print("PASS frontend shell")

    status, health = _json_call(opener, api_url, "/health")
    if status != 200 or not isinstance(health, dict) or health.get("status") != "ok":
        raise SmokeFailure(f"Database health check failed: {health!r}")
    print("PASS database health")

    status, login = _json_call(
        opener, api_url, "/auth/login", method="POST", payload={"api_key": api_key}
    )
    if status != 200 or not isinstance(login, dict) or login.get("status") != "authenticated":
        raise SmokeFailure("API-key login failed")
    session_token = next(
        (cookie.value for cookie in cookies if cookie.name == "forgesight_session"), None
    )
    csrf_token = next(
        (cookie.value for cookie in cookies if cookie.name == "forgesight_csrf"), None
    )
    if not session_token or not csrf_token:
        raise SmokeFailure("Login did not issue the expected session and CSRF cookies")
    status, session = _json_call(opener, api_url, "/auth/session")
    if status != 200 or not isinstance(session, dict) or session.get("status") != "authenticated":
        raise SmokeFailure("The authenticated session could not be read")
    print("PASS authentication")

    csrf_headers = {
        "Origin": base_url.rstrip("/"),
        "X-ForgeSight-CSRF": csrf_token,
    }
    if persisted_state is not None:
        _verify_persisted_state(opener, api_url, persisted_state)
        _logout_and_check_revocation(opener, api_url, session_token, csrf_headers)
        return

    asset_id = f"CI-SMOKE-{uuid4().hex}"
    status, asset = _json_call(
        opener,
        api_url,
        "/assets",
        method="POST",
        payload={"external_id": asset_id, "name": "Disposable deployment smoke record"},
        headers=csrf_headers,
    )
    if status != 201 or not isinstance(asset, dict) or asset.get("external_id") != asset_id:
        raise SmokeFailure(f"Could not persist a smoke asset: {asset!r}")
    status, assets = _json_call(opener, api_url, "/assets")
    if status != 200 or not isinstance(assets, list) or not any(
        isinstance(item, dict) and item.get("external_id") == asset_id for item in assets
    ):
        raise SmokeFailure("The smoke asset was not returned by the database-backed list API")

    image = _smoke_png()
    image_sha256 = hashlib.sha256(image).hexdigest()
    source_id = f"CI-SMOKE-{uuid4().hex}"
    status, inspection = _multipart_call(
        opener,
        api_url,
        "/inspections",
        {
            "asset_external_id": asset_id,
            "source_id": source_id,
            "product_code": "CI-SMOKE",
            "batch_id": f"CI-{uuid4().hex[:12]}",
        },
        image,
        csrf_headers,
    )
    if (
        status != 201
        or not isinstance(inspection, dict)
        or inspection.get("image_sha256") != image_sha256
        or inspection.get("status") != "not_evaluated"
    ):
        raise SmokeFailure(f"Could not persist smoke inspection and image: {inspection!r}")
    retrieved_image = _image_call(opener, api_url, f"/inspections/{inspection['id']}/image")
    if hashlib.sha256(retrieved_image).hexdigest() != image_sha256:
        raise SmokeFailure("The retrieved inspection image does not match the uploaded content")
    print("PASS authenticated database and media write/read")

    status, review = _json_call(
        opener,
        api_url,
        f"/inspections/{inspection['id']}/reviews",
        method="POST",
        payload={"disposition": "inconclusive", "reason": "Disposable CI deployment smoke check"},
        headers=csrf_headers,
    )
    if status != 201 or not isinstance(review, dict) or review.get("disposition") != "inconclusive":
        raise SmokeFailure("Could not persist a human review in the deployed API")
    print("PASS inspection review")

    _logout_and_check_revocation(opener, api_url, session_token, csrf_headers)
    if state_file is not None:
        try:
            state_file.parent.mkdir(parents=True, exist_ok=True)
            state_file.write_text(
                json.dumps(
                    {
                        "asset_id": asset_id,
                        "inspection_id": inspection["id"],
                        "image_sha256": image_sha256,
                        "revoked_session_token": session_token,
                    }
                ),
                encoding="utf-8",
            )
        except OSError as exc:
            raise SmokeFailure("Could not write deployment smoke persistence state") from exc


def _read_state(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SmokeFailure("Could not read deployment smoke persistence state") from exc
    if not isinstance(value, dict):
        raise SmokeFailure("The smoke persistence state file must contain a JSON object")
    return value


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    parser.add_argument(
        "--skip-frontend", action="store_true", help="Run API checks against a backend-only host"
    )
    state_options = parser.add_mutually_exclusive_group()
    state_options.add_argument(
        "--state-file", type=Path, help="Write disposable state for a post-restart check"
    )
    state_options.add_argument(
        "--verify-state", type=Path, help="Verify state written before an API restart"
    )
    args = parser.parse_args()
    api_key = os.environ.get("APP_API_KEY")
    if not api_key:
        parser.error("APP_API_KEY must be supplied through the environment")
    try:
        persisted_state = _read_state(args.verify_state) if args.verify_state else None
        run(
            args.base_url,
            api_key,
            check_frontend=not args.skip_frontend,
            state_file=args.state_file,
            persisted_state=persisted_state,
        )
    except SmokeFailure as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
