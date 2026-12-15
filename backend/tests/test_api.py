import multiprocessing
import time
from base64 import b64decode
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from threading import Barrier
from typing import Any, cast
from unittest.mock import Mock
from uuid import uuid4

import pytest
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError

from alembic import command
from forgesight import security
from forgesight.api import create_app
from forgesight.config import Settings
from forgesight.db import get_session, normalize_database_url
from forgesight.ml.baseline import train_baseline
from forgesight.models import AuditEvent, RevokedSession

TEST_KEY = "test-only-secret-0123456789abcdef0123456789"


def logout_session_in_process(
    database_url: str,
    storage_path: str,
    model_path: str,
    session_cookie: str,
    csrf_token: str,
    result_queue: Any,
) -> None:
    settings = Settings(
        app_api_key=SecretStr(TEST_KEY),
        tenant_id="test-tenant",
        database_url=database_url,
        storage_path=Path(storage_path),
        model_path=Path(model_path),
        auto_create_schema=True,
        allowed_origins="http://testserver",
    )
    with TestClient(create_app(settings)) as process_client:
        process_client.cookies.set(security.COOKIE_NAME, session_cookie)
        process_client.cookies.set(security.CSRF_COOKIE_NAME, csrf_token)
        process_client.headers[security.CSRF_HEADER_NAME] = csrf_token
        response = process_client.post("/api/v1/auth/logout")
        result_queue.put((response.status_code, response.json().get("detail", "")))


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    settings = Settings(
        app_api_key=SecretStr(TEST_KEY),
        tenant_id="test-tenant",
        database_url=f"sqlite:///{(tmp_path / 'test.sqlite3').as_posix()}",
        storage_path=tmp_path / "storage",
        model_path=tmp_path / "models" / "current.npz",
        auto_create_schema=True,
        allowed_origins="http://testserver",
    )
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client


def make_image(color: tuple[int, int, int] = (100, 120, 130)) -> bytes:
    stream = BytesIO()
    Image.new("RGB", (32, 24), color).save(stream, format="PNG")
    return stream.getvalue()


def login(client: TestClient) -> None:
    response = client.post("/api/v1/auth/login", json={"api_key": TEST_KEY})
    assert response.status_code == 200
    client.headers[security.CSRF_HEADER_NAME] = (
        client.cookies.get(security.CSRF_COOKIE_NAME, "") or ""
    )


def create_asset(client: TestClient) -> dict[str, Any]:
    response = client.post(
        "/api/v1/assets", json={"external_id": "WS-01", "name": "Visual station"}
    )
    assert response.status_code == 201
    return cast(dict[str, Any], response.json())


def upload(
    client: TestClient, *, image: bytes | None = None, source_id: str = "CAM-001"
) -> Any:
    return client.post(
        "/api/v1/inspections",
        data={
            "asset_external_id": "WS-01",
            "source_id": source_id,
            "product_code": "PART-A",
            "batch_id": "LOT-01",
        },
        files={"image": ("image.png", image or make_image(), "image/png")},
    )


def test_health_is_public_and_protected_routes_require_login(client: TestClient) -> None:
    assert client.get("/api/v1/health").json()["status"] == "ok"
    assert client.get("/api/v1/assets").status_code == 401
    assert client.post("/api/v1/auth/login", json={"api_key": "incorrect"}).status_code == 422
    assert client.post("/api/v1/auth/login", json={"api_key": "x" * 32}).status_code == 401


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"database_url": "sqlite:///./storage/forgesight.db"}, "requires a PostgreSQL"),
        (
            {
                "database_url": "postgresql+psycopg://app:secret@db.example/forgesight?sslmode=require",
                "allowed_origins": "http://forge.example",
            },
            "exact HTTPS origins",
        ),
        (
            {
                "database_url": "postgresql+psycopg://app:secret@db.example/forgesight?sslmode=require",
                "allowed_origins": "https://forge.example,https://*",
            },
            "exact HTTPS origins",
        ),
        (
            {
                "database_url": "postgresql+psycopg://app:secret@db.example/forgesight",
                "allowed_origins": "https://forge.example",
            },
            "must require TLS",
        ),
        (
            {
                "database_url": "LOAD_FROM_A_SECRET_MANAGER",
                "allowed_origins": "https://forge.example",
            },
            "valid PostgreSQL SQLAlchemy URL",
        ),
    ],
    ids=[
        "sqlite-in-production",
        "non-tls-origin",
        "wildcard-origin",
        "postgres-without-tls",
        "database-url-placeholder",
    ],
)
def test_production_configuration_rejects_insecure_database_or_origin(
    overrides: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        Settings(app_api_key=SecretStr(TEST_KEY), app_env="production", **overrides)


def test_production_configuration_accepts_postgres_and_exact_https_origins() -> None:
    settings = Settings(
        app_api_key=SecretStr(TEST_KEY),
        app_env="production",
        database_url="postgresql+psycopg://app:secret@db.example/forgesight?sslmode=require",
        allowed_origins="https://forge.example,https://quality.example:8443",
    )
    assert settings.cors_origins == ["https://forge.example", "https://quality.example:8443"]


def test_settings_loads_neon_environment_file_after_local_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".env").write_text("DATABASE_URL=sqlite:///local.sqlite3\n")
    (tmp_path / ".env.local").write_text(
        "DATABASE_URL=postgresql+psycopg://app:test-password@db.example/forgesight?sslmode=require\n"
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DATABASE_URL", raising=False)

    settings = Settings()  # type: ignore[call-arg]

    assert settings.database_url.startswith("postgresql+psycopg://app:")


def test_standard_postgresql_url_is_normalized_to_installed_psycopg_driver() -> None:
    normalized = normalize_database_url(
        "postgresql://app:escaped%40password@db.example/forgesight?sslmode=require"
    )
    parsed = make_url(normalized)
    assert parsed.drivername == "postgresql+psycopg"
    assert parsed.password == "escaped@password"
    assert parsed.query["sslmode"] == "require"


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/auth/session",
        "/api/v1/model",
        "/api/v1/assets",
        "/api/v1/inspections",
        "/api/v1/inspections/summary",
        "/api/v1/audit-events",
    ],
)
def test_protected_read_routes_reject_missing_session(client: TestClient, path: str) -> None:
    assert client.get(path).status_code == 401


def test_health_reports_database_unavailable_as_service_unavailable(client: TestClient) -> None:
    def unavailable_session() -> Iterator[Mock]:
        session = Mock()
        session.execute.side_effect = OperationalError("SELECT 1", {}, RuntimeError("offline"))
        yield session

    app = cast(FastAPI, client.app)
    app.dependency_overrides[get_session] = unavailable_session
    try:
        response = client.get("/api/v1/health")
    finally:
        app.dependency_overrides.pop(get_session, None)
    assert response.status_code == 503
    assert response.json()["detail"] == "Database unavailable"


def test_protected_route_fails_closed_when_revocation_store_is_unavailable(
    client: TestClient,
) -> None:
    login(client)

    def unavailable_session() -> Iterator[Mock]:
        session = Mock()
        session.get.side_effect = OperationalError("SELECT", {}, RuntimeError("offline"))
        yield session

    app = cast(FastAPI, client.app)
    app.dependency_overrides[get_session] = unavailable_session
    try:
        response = client.get("/api/v1/auth/session")
    finally:
        app.dependency_overrides.pop(get_session, None)
    assert response.status_code == 503
    assert response.json()["detail"] == "Session validation is temporarily unavailable"


def test_session_cookie_is_signed_http_only_and_expires_server_side(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    response = client.post("/api/v1/auth/login", json={"api_key": TEST_KEY})
    assert response.status_code == 200
    cookie = client.cookies.get(security.COOKIE_NAME)
    assert cookie and cookie != TEST_KEY
    assert "HttpOnly" in response.headers["set-cookie"]
    assert "SameSite=strict" in response.headers["set-cookie"]
    assert client.cookies.get(security.CSRF_COOKIE_NAME)
    assert security.CSRF_COOKIE_NAME in response.headers["set-cookie"]
    assert client.get("/api/v1/auth/session").status_code == 200
    monkeypatch.setattr(time, "time", lambda: 2_000_000_000)
    assert client.get("/api/v1/auth/session").status_code == 401


def test_logout_revokes_a_copied_session_cookie(client: TestClient) -> None:
    login(client)
    copied_session = client.cookies.get(security.COOKIE_NAME)
    assert copied_session

    logout_response = client.post("/api/v1/auth/logout")
    assert logout_response.status_code == 200

    client.cookies.set(security.COOKIE_NAME, copied_session)
    response = client.get("/api/v1/auth/session")
    assert response.status_code == 401
    assert response.json()["detail"] == "Session has been revoked"


def test_concurrent_logout_requests_revoke_the_session_once(client: TestClient) -> None:
    login(client)
    barrier = Barrier(2)

    def submit_logout() -> int:
        barrier.wait(timeout=5)
        return client.post("/api/v1/auth/logout").status_code

    with ThreadPoolExecutor(max_workers=2) as workers:
        statuses = list(workers.map(lambda _: submit_logout(), range(2)))

    assert 200 in statuses
    assert set(statuses) <= {200, 401, 503}
    assert client.get("/api/v1/auth/session").status_code == 401
    app = cast(FastAPI, client.app)
    with app.state.session_factory() as db_session:
        logout_events = db_session.scalars(
            select(AuditEvent).where(AuditEvent.action == "auth.logout")
        ).all()
    assert len(logout_events) == 1


def test_logout_revocation_is_visible_across_python_processes(client: TestClient) -> None:
    login(client)
    session_cookie = client.cookies.get(security.COOKIE_NAME)
    csrf_token = client.cookies.get(security.CSRF_COOKIE_NAME)
    assert session_cookie and csrf_token
    settings = cast(FastAPI, client.app).state.settings
    process_context = multiprocessing.get_context("spawn")
    result_queue = process_context.Queue()
    process = process_context.Process(
        target=logout_session_in_process,
        args=(
            settings.database_url,
            str(settings.storage_path),
            str(settings.model_path),
            session_cookie,
            csrf_token,
            result_queue,
        ),
    )
    process.start()
    process.join(timeout=30)
    if process.is_alive():
        process.terminate()
        process.join(timeout=5)
        pytest.fail("session revocation worker did not finish within 30 seconds")
    assert process.exitcode == 0
    status_code, detail = result_queue.get(timeout=3)
    result_queue.close()
    result_queue.join_thread()

    assert status_code == 200, detail
    response = client.get("/api/v1/auth/session")
    assert response.status_code == 401
    assert response.json()["detail"] == "Session has been revoked"


def test_logout_does_not_report_success_when_revocation_cannot_be_saved(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    login(client)

    def fail_commit(_session: object) -> None:
        raise OperationalError("COMMIT", {}, RuntimeError("offline"))

    with monkeypatch.context() as scoped:
        scoped.setattr("sqlalchemy.orm.Session.commit", fail_commit)
        response = client.post("/api/v1/auth/logout")

    assert response.status_code == 503
    assert "Logout could not be persisted" in response.json()["detail"]
    assert client.get("/api/v1/auth/session").status_code == 200


def test_login_does_not_issue_a_cookie_when_auth_state_cannot_be_persisted(
    client: TestClient,
) -> None:
    app = cast(FastAPI, client.app)
    original_factory = app.state.session_factory
    unavailable_factory = Mock()
    unavailable_factory.begin.side_effect = OperationalError(
        "BEGIN", {}, RuntimeError("offline")
    )
    app.state.session_factory = unavailable_factory
    try:
        response = client.post("/api/v1/auth/login", json={"api_key": TEST_KEY})
    finally:
        app.state.session_factory = original_factory

    assert response.status_code == 503
    assert security.COOKIE_NAME not in response.headers.get("set-cookie", "")


def test_successful_login_prunes_only_expired_revocation_markers(client: TestClient) -> None:
    now = datetime.now(UTC)
    expired_id = str(uuid4())
    active_id = str(uuid4())
    app = cast(FastAPI, client.app)
    with app.state.session_factory.begin() as session:
        session.add_all(
            [
                RevokedSession(
                    session_id=expired_id,
                    tenant_id="test-tenant",
                    expires_at=now - timedelta(seconds=1),
                    revoked_at=now - timedelta(hours=9),
                ),
                RevokedSession(
                    session_id=active_id,
                    tenant_id="test-tenant",
                    expires_at=now + timedelta(hours=1),
                    revoked_at=now,
                ),
            ]
        )

    response = client.post("/api/v1/auth/login", json={"api_key": TEST_KEY})
    assert response.status_code == 200
    with app.state.session_factory() as session:
        assert session.get(RevokedSession, expired_id) is None
        assert session.get(RevokedSession, active_id) is not None


def test_signed_session_is_bound_to_its_configured_tenant(
    client: TestClient, tmp_path: Path
) -> None:
    login(client)
    session_cookie = client.cookies.get(security.COOKIE_NAME)
    assert session_cookie
    other_settings = Settings(
        app_api_key=SecretStr(TEST_KEY),
        tenant_id="another-tenant",
        database_url=f"sqlite:///{(tmp_path / 'other-tenant.sqlite3').as_posix()}",
        storage_path=tmp_path / "other-tenant-storage",
        model_path=tmp_path / "other-tenant-models" / "current.npz",
        auto_create_schema=True,
        allowed_origins="http://testserver",
    )
    with TestClient(create_app(other_settings)) as other_client:
        other_client.cookies.set(security.COOKIE_NAME, session_cookie)
        response = other_client.get("/api/v1/auth/session")
    assert response.status_code == 401


def test_asset_creation_and_duplicate_conflict(client: TestClient) -> None:
    login(client)
    assert create_asset(client)["external_id"] == "WS-01"
    duplicate = client.post("/api/v1/assets", json={"external_id": "WS-01", "name": "Duplicate"})
    assert duplicate.status_code == 409


def test_inspection_search_filter_sort_pagination_and_summary_are_database_backed(
    client: TestClient,
) -> None:
    login(client)
    create_asset(client)
    sources = [f"OBS-{suffix}" for suffix in ("C", "A", "B")]
    for source_id in sources:
        response = upload(client, source_id=source_id)
        assert response.status_code == 201

    page = client.get(
        "/api/v1/inspections",
        params={"limit": 1, "offset": 1, "sort_by": "source_id", "sort_order": "asc"},
    )
    assert page.status_code == 200
    assert page.headers["x-total-count"] == "3"
    assert [row["source_id"] for row in page.json()] == ["OBS-B"]

    filtered = client.get(
        "/api/v1/inspections", params={"search": "OBS-A", "status": "not_evaluated"}
    )
    assert [row["source_id"] for row in filtered.json()] == ["OBS-A"]
    literal_wildcard = client.get("/api/v1/inspections", params={"search": "%"})
    assert literal_wildcard.headers["x-total-count"] == "0"

    summary = client.get("/api/v1/inspections/summary")
    assert summary.status_code == 200
    assert summary.json() == {
        "total": 3,
        "needs_review": 3,
        "by_status": {"not_evaluated": 3},
    }


@pytest.mark.parametrize("params", [
    {"limit": 0},
    {"limit": 201},
    {"offset": -1},
    {"sort_by": "batch_id"},
    {"status": "not-a-real-status"},
])
def test_inspection_list_rejects_invalid_query_options(
    client: TestClient, params: dict[str, Any]
) -> None:
    login(client)
    assert client.get("/api/v1/inspections", params=params).status_code == 422


def test_state_changing_requests_require_session_bound_csrf_and_allowed_origin(
    client: TestClient,
) -> None:
    login(client)
    csrf = client.cookies.get(security.CSRF_COOKIE_NAME)
    assert csrf
    missing_header = client.post(
        "/api/v1/assets",
        json={"external_id": "WS-CSRF", "name": "CSRF station"},
        headers={security.CSRF_HEADER_NAME: ""},
    )
    assert missing_header.status_code == 403
    forged_origin = client.post(
        "/api/v1/assets",
        json={"external_id": "WS-CSRF", "name": "CSRF station"},
        headers={"Origin": "https://attacker.example"},
    )
    assert forged_origin.status_code == 403
    accepted = client.post(
        "/api/v1/assets",
        json={"external_id": "WS-CSRF", "name": "CSRF station"},
        headers={security.CSRF_HEADER_NAME: csrf, "Origin": "http://testserver"},
    )
    assert accepted.status_code == 201


def test_upload_without_model_is_explicitly_not_evaluated(client: TestClient) -> None:
    login(client)
    create_asset(client)
    response = upload(client)
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "not_evaluated"
    assert body["prediction"]["status"] == "not_evaluated"
    assert body["prediction"]["score"] is None
    assert "not evaluated" in body["prediction"]["limitation"]
    assert client.get(f"/api/v1/inspections/{body['id']}/image").content == make_image()


def test_upload_is_idempotent_and_conflicting_replay_is_rejected(client: TestClient) -> None:
    login(client)
    create_asset(client)
    first = upload(client)
    second = upload(client)
    assert first.status_code == 201 and second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    conflict = upload(client, image=make_image((220, 20, 10)))
    assert conflict.status_code == 409


def test_concurrent_identical_uploads_do_not_create_duplicate_inspections(
    client: TestClient, tmp_path: Path,
) -> None:
    login(client)
    create_asset(client)
    start = Barrier(2)

    def submit() -> int:
        start.wait(timeout=5)
        return int(upload(client, image=make_image(), source_id="CAM-CONCURRENT").status_code)

    with ThreadPoolExecutor(max_workers=2) as workers:
        statuses = list(workers.map(lambda _: submit(), range(2)))

    assert statuses.count(201) == 1
    assert all(code in {200, 201, 503} for code in statuses)
    listing = client.get("/api/v1/inspections", params={"limit": 10})
    assert listing.status_code == 200
    assert listing.headers["x-total-count"] == "1"
    assert len(listing.json()) == 1
    stored_images = list(
        (tmp_path / "storage" / "tenants" / "test-tenant" / "inspections").glob("*")
    )
    assert len(stored_images) == 1


def test_end_to_end_inference_is_scoped_and_remains_advisory(tmp_path: Path) -> None:
    model_path = tmp_path / "models" / "current.npz"
    normal_a = tmp_path / "normal-a.png"
    normal_b = tmp_path / "normal-b.png"
    Image.new("L", (64, 64), 114).save(normal_a)
    Image.new("L", (64, 64), 115).save(normal_b)
    train_baseline(
        [normal_a, normal_b],
        model_path,
        product_code="PART-A",
        asset_external_id="WS-01",
        source_description="synthetic integration fixtures",
        rights_reference="synthetic generated test data",
    )
    settings = Settings(
        app_api_key=SecretStr(TEST_KEY),
        tenant_id="test-tenant",
        database_url=f"sqlite:///{(tmp_path / 'e2e.sqlite3').as_posix()}",
        storage_path=tmp_path / "media",
        model_path=model_path,
        auto_create_schema=True,
    )
    with TestClient(create_app(settings)) as test_client:
        login(test_client)
        create_asset(test_client)
        model = test_client.get("/api/v1/model").json()
        assert model["available"] is True
        response = upload(test_client, image=make_image((220, 20, 10)))
        assert response.status_code == 201
        result = response.json()
        assert result["status"] == "anomaly_review"
        assert result["prediction"]["model_version"] == "fixed-view-mad-v1"
        assert result["prediction"]["threshold"] == 0.35
        assert result["prediction"]["evidence"]
        assert "advisory" in result["prediction"]["limitation"].lower()
        assert "disposition" in result["prediction"]["limitation"].lower()


def test_invalid_image_and_missing_asset_are_rejected(client: TestClient) -> None:
    login(client)
    invalid = client.post(
        "/api/v1/inspections",
        data={
            "asset_external_id": "missing",
            "source_id": "A",
            "product_code": "P",
            "batch_id": "B",
        },
        files={"image": ("bad.png", b"not an image", "image/png")},
    )
    assert invalid.status_code == 404
    create_asset(client)
    bad_image = upload(client, image=b"not an image")
    assert bad_image.status_code == 422


def test_png_with_invalid_checksum_is_rejected_without_server_error(client: TestClient) -> None:
    login(client)
    create_asset(client)
    malformed_png = b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/XioAAAAASUVORK5CYII="
    )
    response = upload(client, image=malformed_png)
    assert response.status_code == 422
    assert response.json()["detail"] == "Upload is not a valid supported image"


def test_review_is_attributed_and_audited(client: TestClient) -> None:
    login(client)
    create_asset(client)
    inspection = upload(client).json()
    response = client.post(
        f"/api/v1/inspections/{inspection['id']}/reviews",
        json={
            "disposition": "inconclusive",
            "reason": "Needs a second manual check",
        },
    )
    assert response.status_code == 201
    assert response.json()["reviewer"] == "dev-service-account"
    events = client.get("/api/v1/audit-events").json()
    assert any(event["action"] == "inspection.review.inconclusive" for event in events)


def test_cross_tenant_inspection_is_not_disclosed(client: TestClient) -> None:
    login(client)
    response = client.get("/api/v1/inspections/00000000-0000-0000-0000-000000000000")
    assert response.status_code == 404


def test_alembic_upgrade_downgrade_and_reupgrade_is_repeatable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database_path = tmp_path / "migration-roundtrip.sqlite3"
    database_url = f"sqlite:///{database_path.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))

    command.upgrade(config, "head")
    engine = create_engine(database_url)
    try:
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        assert {
            "process_measurements",
            "process_measurement_associations",
            "revoked_sessions",
        } <= tables
        assert inspector.get_foreign_keys("process_measurement_associations")

        command.downgrade(config, "base")
        downgraded_tables = set(inspect(engine).get_table_names())
        assert "process_measurements" not in downgraded_tables
        assert "process_measurement_associations" not in downgraded_tables
        assert "revoked_sessions" not in downgraded_tables

        command.upgrade(config, "head")
        upgraded_tables = set(inspect(engine).get_table_names())
        assert {
            "process_measurements",
            "process_measurement_associations",
            "revoked_sessions",
        } <= upgraded_tables
    finally:
        engine.dispose()


def test_openapi_documents_idempotent_writes_and_failure_responses(client: TestClient) -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    document = response.json()
    paths = document["paths"]

    measurement = paths["/api/v1/assets/{asset_external_id}/measurements"]["post"]
    assert {"200", "201", "404", "409", "422", "503"} <= set(measurement["responses"])
    measurement_schema = measurement["requestBody"]["content"]["application/json"]["schema"]
    assert measurement_schema["$ref"].endswith("/ProcessMeasurementCreate")
    assert "source_id" in document["components"]["schemas"]["ProcessMeasurementCreate"]["required"]

    association_path = paths[
        "/api/v1/inspections/{inspection_id}/measurement-associations"
    ]
    association = association_path["post"]
    assert {"200", "201", "404", "409", "422", "503"} <= set(association["responses"])
    retract = paths[
        "/api/v1/inspections/{inspection_id}/measurement-associations/{association_id}/retract"
    ]["post"]
    assert {"200", "404", "409", "422", "503"} <= set(retract["responses"])

    inspection = paths["/api/v1/inspections"]["post"]
    assert {"200", "201", "404", "409", "413", "422", "503"} <= set(inspection["responses"])


def test_openapi_contract_covers_every_implemented_api_operation(client: TestClient) -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    document = response.json()
    paths = document["paths"]
    expected = {
        "/api/v1/health": {"get": {"200", "503"}},
        "/api/v1/auth/login": {"post": {"200", "401", "422", "503"}},
        "/api/v1/auth/register": {"post": {"201", "403", "409", "422"}},
        "/api/v1/auth/otp/request": {"post": {"200", "401", "422", "423", "429", "503"}},
        "/api/v1/auth/login-otp/request": {"post": {"200", "401", "422", "423", "429", "503"}},
        "/api/v1/auth/otp/resend": {
            "post": {"200", "400", "401", "404", "422", "423", "429", "503"}
        },
        "/api/v1/auth/login-otp/resend": {
            "post": {"200", "400", "401", "404", "422", "423", "429", "503"}
        },
        "/api/v1/auth/otp/verify": {"post": {"200", "401", "403", "422", "423"}},
        "/api/v1/auth/login-otp/verify": {"post": {"200", "401", "403", "422", "423"}},
        "/api/v1/users/me/profile": {"patch": {"200", "404", "422"}},
        "/api/v1/auth/login/start": {"post": {"200", "401", "403", "422", "423", "429", "503"}},
        "/api/v1/auth/login/resend-otp": {
            "post": {"200", "400", "403", "404", "422", "423", "429", "503"}
        },
        "/api/v1/auth/login/verify-otp": {"post": {"200", "401", "403", "422", "423", "503"}},
        "/api/v1/auth/otp-config": {"get": {"200"}, "put": {"200", "422"}},
        "/api/v1/auth/otp-lockouts/{email}/unlock": {"post": {"200", "404"}},
        "/api/v1/auth/oidc/config": {"get": {"200"}},
        "/api/v1/auth/oidc/session": {"post": {"200", "401", "403", "429", "503"}},
        "/api/v1/auth/logout": {"post": {"200", "401", "403"}},
        "/api/v1/auth/session": {"get": {"200"}},
        "/api/v1/roles": {"get": {"200"}},
        "/api/v1/users": {"get": {"200"}, "post": {"201", "409", "422"}},
        "/api/v1/users/{user_id}/status": {"post": {"200", "404", "422"}},
        "/api/v1/tenants": {"get": {"200"}, "post": {"201", "409", "422"}},
        "/api/v1/admin/overview": {"get": {"200"}},
        "/api/v1/admin/users": {"get": {"200"}, "post": {"201", "409", "422"}},
        "/api/v1/admin/users/{user_id}/sync-keycloak": {"post": {"200", "404"}},
        "/api/v1/admin/tenants/{tenant_id}/summary": {"get": {"200", "404"}},
        "/api/v1/model": {"get": {"200"}},
        "/api/v1/assets": {
            "get": {"200"},
            "post": {"201", "409", "422"},
        },
        "/api/v1/assets/{external_id}": {
            "delete": {"200", "404", "409"},
        },
        "/api/v1/assets/{asset_external_id}/maintenance-records": {
            "get": {"200", "404"},
            "post": {"201", "404", "409", "422"},
        },
        "/api/v1/assets/{asset_external_id}/measurements": {
            "get": {"200", "404", "422"},
            "post": {"200", "201", "404", "409", "422", "503"},
        },
        "/api/v1/products": {
            "get": {"200"},
            "post": {"201", "409", "422"},
        },
        "/api/v1/products/{product_id}/components": {
            "get": {"200", "404"},
            "post": {"201", "404", "409", "422"},
        },
        "/api/v1/batches": {
            "get": {"200"},
            "post": {"201", "404", "409", "422"},
        },
        "/api/v1/batches/{batch_id}/status": {
            "post": {"200", "404", "409", "422"},
        },
        "/api/v1/inspections/{inspection_id}/measurement-associations": {
            "get": {"200", "404", "422"},
            "post": {"200", "201", "404", "409", "422", "503"},
        },
        "/api/v1/inspections/{inspection_id}/measurement-associations/{association_id}/retract": {
            "post": {"200", "404", "409", "422", "503"},
        },
        "/api/v1/inspections": {
            "get": {"200", "422"},
            "post": {"200", "201", "404", "409", "413", "422", "503"},
        },
        "/api/v1/inspections/summary": {"get": {"200"}},
        "/api/v1/inspections/{inspection_id}": {"get": {"200", "404", "422"}},
        "/api/v1/inspections/{inspection_id}/image": {"get": {"200", "404", "422"}},
        "/api/v1/inspections/{inspection_id}/reviews": {
            "get": {"200", "404"},
            "post": {"201", "404", "422"},
        },
        "/api/v1/datasets": {"get": {"200"}, "post": {"201", "409", "422"}},
        "/api/v1/datasets/{dataset_id}/versions": {
            "get": {"200", "404"},
            "post": {"201", "404", "409", "422"},
        },
        "/api/v1/models": {"get": {"200"}, "post": {"201", "404", "409", "422"}},
        "/api/v1/models/{model_id}/versions": {
            "get": {"200", "404"},
            "post": {"201", "404", "409", "422"},
        },
        "/api/v1/models/{model_id}/versions/{version_id}/transition": {
            "post": {"200", "404", "409", "422"},
        },
        "/api/v1/approvals": {"get": {"200"}, "post": {"201", "422"}},
        "/api/v1/approvals/{approval_id}/decide": {"post": {"200", "404", "409", "422"}},
        "/api/v1/workflows": {"get": {"200"}, "post": {"201", "409", "422"}},
        "/api/v1/workflow-executions": {"get": {"200"}, "post": {"201", "404", "422"}},
        "/api/v1/workflow-executions/{execution_id}/transition": {
            "post": {"200", "404", "409", "422"},
        },
        "/api/v1/notifications": {"get": {"200"}},
        "/api/v1/notifications/{notification_id}/acknowledge": {"post": {"200", "404"}},
        "/api/v1/audit-events": {"get": {"200", "422"}},
        "/api/v1/reports/inspections": {"get": {"200", "422"}},
        "/api/v1/intelligence/fingerprints": {"get": {"200"}, "post": {"201", "404", "409", "422"}},
        "/api/v1/intelligence/fingerprints/{fingerprint_id}/approve": {
            "post": {"200", "404", "409"},
        },
        "/api/v1/intelligence/forecasts": {"get": {"200"}, "post": {"201", "404", "422"}},
        "/api/v1/intelligence/investigations": {"get": {"200"}, "post": {"201", "404", "422"}},
        "/api/v1/intelligence/adaptive-plans": {"get": {"200"}, "post": {"201", "404", "422"}},
        "/api/v1/intelligence/adaptive-plans/{plan_id}/approve": {
            "post": {"200", "404", "409", "422"},
        },
        "/api/v1/intelligence/quality-memory": {"get": {"200"}, "post": {"201", "404", "422"}},
        "/api/v1/intelligence/quality-memory/{entry_id}/adjudicate": {
            "post": {"200", "404", "422"},
        },
        "/api/v1/intelligence/simulations": {"get": {"200"}, "post": {"201", "404", "422"}},
        "/api/v1/terminals": {"get": {"200"}, "post": {"201", "404", "409", "422"}},
        "/api/v1/terminals/{terminal_id}/test-pa": {"post": {"200", "404"}},
        "/api/v1/streams": {"get": {"200"}, "post": {"201", "404", "422"}},
        "/api/v1/streams/{stream_id}": {"patch": {"200", "404", "422"}},
        "/api/v1/streams/{stream_id}/probe": {"post": {"200", "404"}},
        "/api/v1/streams/{stream_id}/preview": {"get": {"200", "404"}},
        "/api/v1/streams/{stream_id}/simulate-detection": {"post": {"200", "404", "422"}},
        "/api/v1/inspections/videos": {"post": {"202", "404", "413", "415", "422"}},
        "/api/v1/inspections/{inspection_id}/artifacts": {"get": {"200", "404"}},
        "/api/v1/inspections/{inspection_id}/artifacts/{artifact_id}": {"get": {"200", "404"}},
        "/api/v1/inspections/{inspection_id}/gemini-analysis": {"get": {"200", "404"}},
        "/api/v1/alerts": {"get": {"200", "422"}},
        "/api/v1/alerts/sla-report": {"get": {"200"}},
        "/api/v1/alerts/{alert_id}/acknowledge": {"post": {"200", "404", "409", "422"}},
        "/api/v1/alerts/{alert_id}/resolve": {"post": {"200", "404", "409", "422"}},
        "/api/v1/audit-events/verify-chain": {"get": {"200"}},
    }
    api_paths = {path: item for path, item in paths.items() if path.startswith("/api/v1/")}
    assert set(api_paths) == set(expected)
    cookie_scheme = document["components"]["securitySchemes"]["ForgeSightSessionCookie"]
    assert cookie_scheme == {
        "type": "apiKey",
        "in": "cookie",
        "name": security.COOKIE_NAME,
    }
    for path, methods in expected.items():
        operations = {
            method: operation
            for method, operation in api_paths[path].items()
            if method in {"get", "post", "put", "patch", "delete"}
        }
        assert set(operations) == set(methods), path
        for method, required_responses in methods.items():
            operation = operations[method]
            documented_responses = set(operation["responses"])
            assert required_responses <= documented_responses, f"{method.upper()} {path}"
            if path in {
                "/api/v1/health",
                "/api/v1/auth/login",
                "/api/v1/auth/register",
                "/api/v1/auth/otp/request",
                "/api/v1/auth/login-otp/request",
                "/api/v1/auth/otp/resend",
                "/api/v1/auth/login-otp/resend",
                "/api/v1/auth/otp/verify",
                "/api/v1/auth/login-otp/verify",
                "/api/v1/auth/login/start",
                "/api/v1/auth/login/resend-otp",
                "/api/v1/auth/login/verify-otp",
                "/api/v1/auth/oidc/config",
                "/api/v1/auth/oidc/session",
            }:
                assert "security" not in operation
            else:
                assert operation["security"] == [{"ForgeSightSessionCookie": []}]
                assert "401" in operation["responses"]
                assert "503" in operation["responses"]
                if method in {"post", "put", "patch", "delete"}:
                    assert "403" in operation["responses"]
                    parameters = {
                        (parameter["name"], parameter["in"]): parameter
                        for parameter in operation["parameters"]
                    }
                    assert parameters[(security.CSRF_COOKIE_NAME, "cookie")]["required"] is True
                    assert parameters[(security.CSRF_HEADER_NAME, "header")]["required"] is True
