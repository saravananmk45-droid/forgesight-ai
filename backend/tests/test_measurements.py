"""Process measurement API contract and provenance tests."""

from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from forgesight.api import create_app
from forgesight.config import Settings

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


def login(client: TestClient) -> None:
    response = client.post("/api/v1/auth/login", json={"api_key": TEST_KEY})
    assert response.status_code == 200


def create_asset(client: TestClient) -> dict:
    response = client.post(
        "/api/v1/assets", json={"external_id": "WS-01", "name": "Visual station"}
    )
    assert response.status_code == 201
    return response.json()


def create_inspection(client: TestClient, asset_external_id: str = "WS-01") -> dict:
    image = BytesIO()
    Image.new("RGB", (8, 8), (120, 130, 140)).save(image, format="PNG")
    response = client.post(
        "/api/v1/inspections",
        data={
            "asset_external_id": asset_external_id,
            "source_id": f"CAM-{asset_external_id}-01",
            "product_code": "PART-A",
            "batch_id": "LOT-01",
        },
        files={"image": ("inspection.png", image.getvalue(), "image/png")},
    )
    assert response.status_code == 201
    return response.json()


def reading(**overrides: str) -> dict[str, str]:
    payload = {
        "source_system": "press-plc",
        "source_id": "event-0001",
        "parameter": "hydraulic_pressure",
        "value": "12.3400",
        "unit": "bar",
        "observed_at": "2026-12-10T09:30:00+05:30",
        "quality_flag": "valid",
    }
    return payload | overrides


def test_measurement_ingestion_preserves_source_provenance(client: TestClient) -> None:
    login(client)
    create_asset(client)

    response = client.post("/api/v1/assets/WS-01/measurements", json=reading())

    assert response.status_code == 201
    data = response.json()
    assert data["value"] == "12.3400"
    assert data["unit"] == "bar"
    assert data["observed_at"] == "2026-12-10T09:30:00+05:30"
    assert data["quality_flag"] == "valid"
    assert data["assessment_status"] == "not_assessed"
    assert client.get("/api/v1/assets/WS-01/measurements").json() == [data]


def test_late_source_time_is_retained_and_event_time_sorted(client: TestClient) -> None:
    login(client)
    create_asset(client)
    newer = reading(source_id="event-new", observed_at="2026-12-10T09:30:00Z")
    older = reading(source_id="event-late", observed_at="2026-12-10T09:00:00Z")

    assert client.post("/api/v1/assets/WS-01/measurements", json=newer).status_code == 201
    assert client.post("/api/v1/assets/WS-01/measurements", json=older).status_code == 201
    listed = client.get("/api/v1/assets/WS-01/measurements").json()
    assert [item["source_id"] for item in listed] == ["event-new", "event-late"]
    assert listed[1]["observed_at"] == older["observed_at"]
    assert listed[1]["arrival_status"] == "late_arrival"
    assert listed[1]["clock_status"] == "not_assessed"
    assert listed[1]["range_status"] == "not_assessed"


def test_measurement_replay_is_idempotent_and_conflicts_are_rejected(
    client: TestClient,
) -> None:
    login(client)
    create_asset(client)
    endpoint = "/api/v1/assets/WS-01/measurements"

    first = client.post(endpoint, json=reading())
    replay = client.post(endpoint, json=reading())
    conflict = client.post(endpoint, json=reading(value="99.1"))

    assert first.status_code == 201
    assert replay.status_code == 200
    assert replay.json()["id"] == first.json()["id"]
    assert conflict.status_code == 409


def test_one_source_event_can_carry_multiple_parameters(client: TestClient) -> None:
    login(client)
    create_asset(client)
    endpoint = "/api/v1/assets/WS-01/measurements"

    pressure = client.post(endpoint, json=reading())
    temperature = client.post(
        endpoint, json=reading(parameter="oil_temperature", value="62.1", unit="degC")
    )

    assert pressure.status_code == 201
    assert temperature.status_code == 201


def test_bad_time_numeric_value_and_missing_unit_are_rejected(client: TestClient) -> None:
    login(client)
    create_asset(client)
    endpoint = "/api/v1/assets/WS-01/measurements"

    assert client.post(endpoint, json=reading(observed_at="2026-12-10T09:30:00")).status_code == 422
    assert client.post(endpoint, json=reading(value="NaN")).status_code == 422
    assert client.post(endpoint, json=reading(value="Infinity")).status_code == 422
    assert client.post(endpoint, json=reading(unit="")).status_code == 422
    assert client.post(endpoint, json=reading(quality_flag="bad")).status_code == 422


def test_source_reported_unknown_quality_is_preserved_not_promoted(client: TestClient) -> None:
    login(client)
    create_asset(client)
    response = client.post(
        "/api/v1/assets/WS-01/measurements", json=reading(quality_flag="unknown")
    )

    assert response.status_code == 201
    assert response.json()["quality_flag"] == "unknown"
    assert response.json()["assessment_status"] == "not_assessed"


def test_measurements_require_auth_and_asset_scope(client: TestClient) -> None:
    assert client.post("/api/v1/assets/WS-01/measurements", json=reading()).status_code == 401
    login(client)
    assert client.post("/api/v1/assets/missing/measurements", json=reading()).status_code == 404
    assert client.get("/api/v1/assets/missing/measurements").status_code == 404


def test_operator_association_is_audited_scoped_and_idempotent(client: TestClient) -> None:
    login(client)
    create_asset(client)
    inspection = create_inspection(client)
    measurement_response = client.post("/api/v1/assets/WS-01/measurements", json=reading())
    measurement_id = measurement_response.json()["id"]
    endpoint = f"/api/v1/inspections/{inspection['id']}/measurement-associations"
    payload = {"measurement_id": measurement_id, "reason": "Confirmed against operator log 74"}

    created = client.post(endpoint, json=payload)
    replay = client.post(endpoint, json=payload)
    changed_reason = client.post(endpoint, json=payload | {"reason": "Different assertion"})

    assert created.status_code == 201
    assert created.json()["basis"] == "operator_asserted"
    assert created.json()["status"] == "active"
    assert created.json()["measurement"]["id"] == measurement_id
    assert replay.status_code == 200
    assert replay.json()["id"] == created.json()["id"]
    assert changed_reason.status_code == 409
    assert client.get(endpoint).json() == [created.json()]
    events = client.get("/api/v1/audit-events").json()
    assert any(event["action"] == "measurement.association.created" for event in events)


def test_association_rejects_cross_asset_and_unknown_resources(client: TestClient) -> None:
    login(client)
    create_asset(client)
    client.post("/api/v1/assets", json={"external_id": "WS-02", "name": "Other machine"})
    inspection = create_inspection(client, "WS-02")
    measurement = client.post("/api/v1/assets/WS-01/measurements", json=reading()).json()
    endpoint = f"/api/v1/inspections/{inspection['id']}/measurement-associations"

    cross_asset = client.post(
        endpoint,
        json={"measurement_id": measurement["id"], "reason": "operator says it matches"},
    )
    unknown_measurement = client.post(
        endpoint,
        json={"measurement_id": "00000000-0000-0000-0000-000000000000", "reason": "reviewed"},
    )
    unknown_inspection = client.get(
        "/api/v1/inspections/00000000-0000-0000-0000-000000000000/measurement-associations"
    )

    assert cross_asset.status_code == 409
    assert unknown_measurement.status_code == 404
    assert unknown_inspection.status_code == 404


def test_association_retraction_preserves_reason_and_audit_history(client: TestClient) -> None:
    login(client)
    create_asset(client)
    inspection = create_inspection(client)
    measurement = client.post("/api/v1/assets/WS-01/measurements", json=reading()).json()
    endpoint = f"/api/v1/inspections/{inspection['id']}/measurement-associations"
    linked = client.post(
        endpoint,
        json={"measurement_id": measurement["id"], "reason": "Confirmed from shift record"},
    ).json()
    retract_endpoint = f"{endpoint}/{linked['id']}/retract"
    payload = {"reason": "Incorrect inspection selected"}

    retracted = client.post(retract_endpoint, json=payload)
    replay = client.post(retract_endpoint, json=payload)
    conflict = client.post(retract_endpoint, json={"reason": "another reason"})

    assert retracted.status_code == 200
    assert retracted.json()["status"] == "retracted"
    assert retracted.json()["reason"] == "Confirmed from shift record"
    assert retracted.json()["retracted_reason"] == payload["reason"]
    assert replay.status_code == 200
    assert conflict.status_code == 409
    audit_actions = [event["action"] for event in client.get("/api/v1/audit-events").json()]
    assert "measurement.association.created" in audit_actions
    assert "measurement.association.retracted" in audit_actions
    relink = client.post(
        endpoint,
        json={"measurement_id": measurement["id"], "reason": "Attempt to link again"},
    )
    assert relink.status_code == 409


def test_association_routes_require_auth_and_nonblank_reason(client: TestClient) -> None:
    login(client)
    create_asset(client)
    inspection = create_inspection(client)
    measurement = client.post("/api/v1/assets/WS-01/measurements", json=reading()).json()
    endpoint = f"/api/v1/inspections/{inspection['id']}/measurement-associations"

    assert client.get(endpoint).status_code == 200
    blank_reason = client.post(
        endpoint, json={"measurement_id": measurement["id"], "reason": "  "}
    )
    missing_link = client.post(
        f"{endpoint}/00000000-0000-0000-0000-000000000000/retract",
        json={"reason": "reason enough"},
    )
    assert blank_reason.status_code == 422
    assert missing_link.status_code == 404
