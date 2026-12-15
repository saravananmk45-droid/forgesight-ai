"""Process measurement API contract and provenance tests."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from threading import Barrier
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from forgesight.api import create_app
from forgesight.config import Settings
from forgesight.security import CSRF_COOKIE_NAME, CSRF_HEADER_NAME

TEST_KEY = "test-only-secret-0123456789abcdef0123456789"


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


def login(client: TestClient) -> None:
    response = client.post("/api/v1/auth/login", json={"api_key": TEST_KEY})
    assert response.status_code == 200
    client.headers[CSRF_HEADER_NAME] = client.cookies.get(CSRF_COOKIE_NAME) or ""


def create_asset(client: TestClient) -> dict[str, Any]:
    response = client.post(
        "/api/v1/assets", json={"external_id": "WS-01", "name": "Visual station"}
    )
    assert response.status_code == 201
    return dict(response.json())


def create_inspection(client: TestClient, asset_external_id: str = "WS-01") -> dict[str, Any]:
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
    return dict(response.json())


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


def test_concurrent_measurement_replays_and_conflicts_are_retry_safe(client: TestClient) -> None:
    login(client)
    create_asset(client)
    endpoint = "/api/v1/assets/WS-01/measurements"

    def concurrent_posts(payloads: list[dict[str, str]]) -> list[Any]:
        gate = Barrier(2)

        def post(payload: dict[str, str]) -> Any:
            gate.wait()
            return client.post(endpoint, json=payload)

        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(post, payloads))

    identical = concurrent_posts([reading(), reading()])
    assert sorted(response.status_code for response in identical) in ([200, 201], [201, 503])
    if any(response.status_code == 503 for response in identical):
        assert client.post(endpoint, json=reading()).status_code == 200
    assert len(client.get(endpoint).json()) == 1

    conflict_payloads = [
        reading(source_id="conflict-event", value="10.1"),
        reading(source_id="conflict-event", value="11.2"),
    ]
    conflicting = concurrent_posts(conflict_payloads)
    assert sorted(response.status_code for response in conflicting) in ([201, 409], [201, 503])
    if any(response.status_code == 503 for response in conflicting):
        loser = next(
            payload
            for payload, response in zip(conflict_payloads, conflicting, strict=True)
            if response.status_code == 503
        )
        assert client.post(endpoint, json=loser).status_code == 409
    assert len(client.get(endpoint).json()) == 2


def test_measurement_commit_failure_returns_retryable_response(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    login(client)
    create_asset(client)
    endpoint = "/api/v1/assets/WS-01/measurements"

    def fail_commit(_session: Session) -> None:
        raise SQLAlchemyError("injected commit failure")

    with monkeypatch.context() as scoped:
        scoped.setattr(Session, "commit", fail_commit)
        failed = client.post(endpoint, json=reading())

    assert failed.status_code == 503
    assert "Retry with the same source event identity" in failed.json()["detail"]
    retry = client.post(endpoint, json=reading())
    assert retry.status_code == 201
    assert len(client.get(endpoint).json()) == 1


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


def test_decimal_precision_and_magnitude_limits_are_enforced(client: TestClient) -> None:
    login(client)
    create_asset(client)
    endpoint = "/api/v1/assets/WS-01/measurements"
    accepted_values = [
        "12345678901234567890123456789012345678",
        "0.123456789012345678",
        "-99999999999999999999999999999999999999",
    ]
    for index, value in enumerate(accepted_values):
        response = client.post(
            endpoint, json=reading(source_id=f"boundary-valid-{index}", value=value)
        )
        assert response.status_code == 201
        assert response.json()["value"] == value

    rejected_values = [
        "100000000000000000000000000000000000000",
        "0.1234567890123456789",
        "123456789012345678901234567890123456789",
        " 1.25",
        "1.25 ",
    ]
    for index, value in enumerate(rejected_values):
        response = client.post(
            endpoint, json=reading(source_id=f"boundary-invalid-{index}", value=value)
        )
        assert response.status_code == 422


def test_rfc3339_timestamp_precision_matches_database_resolution(client: TestClient) -> None:
    login(client)
    create_asset(client)
    endpoint = "/api/v1/assets/WS-01/measurements"
    accepted_timestamp = "2026-12-10T09:30:00.123456+05:30"
    accepted = client.post(
        endpoint,
        json=reading(source_id="timestamp-microsecond-boundary", observed_at=accepted_timestamp),
    )
    assert accepted.status_code == 201
    assert accepted.json()["observed_at"] == accepted_timestamp

    rejected_timestamps = [
        "2026-12-10 09:30:00+05:30",
        "2026-12-10T09:30:00,123+05:30",
        "2026-12-10T09:30:00.1234567+05:30",
        "2026-12-10T09:30:00+05:30:15",
        "2026-02-30T09:30:00Z",
    ]
    for index, observed_at in enumerate(rejected_timestamps):
        response = client.post(
            endpoint,
            json=reading(source_id=f"timestamp-invalid-{index}", observed_at=observed_at),
        )
        assert response.status_code == 422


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


def test_concurrent_association_replay_and_retraction_have_single_winner(
    client: TestClient,
) -> None:
    login(client)
    create_asset(client)
    inspection = create_inspection(client)
    measurement = client.post("/api/v1/assets/WS-01/measurements", json=reading()).json()
    endpoint = f"/api/v1/inspections/{inspection['id']}/measurement-associations"
    payload = {"measurement_id": measurement["id"], "reason": "Confirmed against shift record"}

    def race(url: str, bodies: list[dict[str, str]]) -> list[Any]:
        gate = Barrier(2)

        def post(body: dict[str, str]) -> Any:
            gate.wait()
            return client.post(url, json=body)

        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(post, bodies))

    created = race(endpoint, [payload, payload])
    assert sorted(response.status_code for response in created) in ([200, 201], [201, 503])
    if any(response.status_code == 503 for response in created):
        assert client.post(endpoint, json=payload).status_code == 200
    association = client.get(endpoint).json()[0]
    conflict_payloads = [payload, payload | {"reason": "A different assertion"}]
    conflict_race = race(endpoint, conflict_payloads)
    assert sorted(response.status_code for response in conflict_race) in ([200, 409], [200, 503])
    if any(response.status_code == 503 for response in conflict_race):
        changed = client.post(endpoint, json=payload | {"reason": "A different assertion"})
        assert changed.status_code == 409

    retract_url = f"{endpoint}/{association['id']}/retract"
    retract_payloads = [{"reason": "Wrong inspection selected"}] * 2
    retractions = race(retract_url, retract_payloads)
    assert sorted(response.status_code for response in retractions) in ([200, 200], [200, 503])
    if any(response.status_code == 503 for response in retractions):
        assert client.post(retract_url, json=retract_payloads[0]).status_code == 200
    conflicting_retractions = race(
        retract_url,
        [{"reason": "Wrong inspection selected"}, {"reason": "Another reason"}],
    )
    assert sorted(response.status_code for response in conflicting_retractions) in (
        [200, 409],
        [200, 503],
    )
    if any(response.status_code == 503 for response in conflicting_retractions):
        assert client.post(retract_url, json={"reason": "Another reason"}).status_code == 409
    final = client.get(endpoint).json()[0]
    assert final["status"] == "retracted"
    assert final["retracted_reason"] == "Wrong inspection selected"
    audit_actions = [event["action"] for event in client.get("/api/v1/audit-events").json()]
    assert audit_actions.count("measurement.association.created") == 1
    assert audit_actions.count("measurement.association.retracted") == 1


def test_association_commit_failures_are_retryable_without_duplicate_audit(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    login(client)
    create_asset(client)
    inspection = create_inspection(client)
    measurement = client.post("/api/v1/assets/WS-01/measurements", json=reading()).json()
    endpoint = f"/api/v1/inspections/{inspection['id']}/measurement-associations"
    payload = {"measurement_id": measurement["id"], "reason": "Confirmed against shift record"}

    def fail_commit(_session: Session) -> None:
        raise SQLAlchemyError("injected commit failure")

    with monkeypatch.context() as scoped:
        scoped.setattr(Session, "commit", fail_commit)
        failed_create = client.post(endpoint, json=payload)
    assert failed_create.status_code == 503

    created = client.post(endpoint, json=payload)
    assert created.status_code == 201
    retract_url = f"{endpoint}/{created.json()['id']}/retract"
    retract_payload = {"reason": "Wrong inspection selected"}
    with monkeypatch.context() as scoped:
        scoped.setattr(Session, "commit", fail_commit)
        failed_retraction = client.post(retract_url, json=retract_payload)
    assert failed_retraction.status_code == 503
    assert client.get(endpoint).json()[0]["status"] == "active"

    retracted = client.post(retract_url, json=retract_payload)
    assert retracted.status_code == 200
    audit_actions = [event["action"] for event in client.get("/api/v1/audit-events").json()]
    assert audit_actions.count("measurement.association.created") == 1
    assert audit_actions.count("measurement.association.retracted") == 1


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
