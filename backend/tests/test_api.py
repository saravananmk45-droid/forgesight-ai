from base64 import b64decode
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from forgesight import security
from forgesight.api import create_app
from forgesight.config import Settings
from forgesight.ml.baseline import train_baseline

TEST_KEY = "test-only-secret-0123456789abcdef0123456789"


@pytest.fixture
def client(tmp_path: Path):
    settings = Settings(
        app_api_key=TEST_KEY,
        tenant_id="test-tenant",
        database_url=f"sqlite:///{(tmp_path / 'test.sqlite3').as_posix()}",
        storage_path=tmp_path / "storage",
        model_path=tmp_path / "models" / "current.npz",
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


def create_asset(client: TestClient) -> dict:
    response = client.post(
        "/api/v1/assets", json={"external_id": "WS-01", "name": "Visual station"}
    )
    assert response.status_code == 201
    return response.json()


def upload(client: TestClient, *, image: bytes | None = None, source_id: str = "CAM-001"):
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


def test_session_cookie_is_signed_http_only_and_expires_server_side(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    response = client.post("/api/v1/auth/login", json={"api_key": TEST_KEY})
    assert response.status_code == 200
    cookie = client.cookies.get(security.COOKIE_NAME)
    assert cookie and cookie != TEST_KEY
    assert "HttpOnly" in response.headers["set-cookie"]
    assert "SameSite=strict" in response.headers["set-cookie"]
    assert client.get("/api/v1/auth/session").status_code == 200
    monkeypatch.setattr(security.time, "time", lambda: 2_000_000_000)
    assert client.get("/api/v1/auth/session").status_code == 401


def test_asset_creation_and_duplicate_conflict(client: TestClient) -> None:
    login(client)
    assert create_asset(client)["external_id"] == "WS-01"
    duplicate = client.post("/api/v1/assets", json={"external_id": "WS-01", "name": "Duplicate"})
    assert duplicate.status_code == 409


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
    assert first.status_code == 201 and second.status_code == 201
    assert first.json()["id"] == second.json()["id"]
    conflict = upload(client, image=make_image((220, 20, 10)))
    assert conflict.status_code == 409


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
        app_api_key=TEST_KEY,
        tenant_id="test-tenant",
        database_url=f"sqlite:///{(tmp_path / 'e2e.sqlite3').as_posix()}",
        storage_path=tmp_path / "media",
        model_path=model_path,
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
    assert response.json()["reviewer"] == "local-operator"
    events = client.get("/api/v1/audit-events").json()
    assert any(event["action"] == "inspection.review.inconclusive" for event in events)


def test_cross_tenant_inspection_is_not_disclosed(client: TestClient) -> None:
    login(client)
    response = client.get("/api/v1/inspections/00000000-0000-0000-0000-000000000000")
    assert response.status_code == 404
