"""Stage 2 backend tests: users, tenants, assets, governance, workflows, and reports."""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from io import BytesIO
from pathlib import Path
from typing import cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import select

from forgesight.api import create_app
from forgesight.config import Settings
from forgesight.models import Role, UserAccount, UserRoleAssignment
from forgesight.rbac import ensure_tenant_and_rbac
from forgesight.security import CSRF_COOKIE_NAME, CSRF_HEADER_NAME, hash_password

TEST_KEY = "test-only-secret-0123456789abcdef0123456789"


def _png_bytes(color: tuple[int, int, int] = (90, 120, 150)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (64, 64), color).save(buf, format="PNG")
    return buf.getvalue()


def _csrf_headers(client: TestClient) -> dict[str, str]:
    token = client.cookies.get(CSRF_COOKIE_NAME)
    assert token
    return {CSRF_HEADER_NAME: token}


def _login_api_key(client: TestClient) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"api_key": TEST_KEY})
    assert resp.status_code == 200
    return _csrf_headers(client)


def _login_user(client: TestClient, username: str, password: str) -> dict[str, str]:
    client.cookies.clear()
    resp = client.post(
        "/api/v1/auth/login", json={"username": username, "password": password}
    )
    assert resp.status_code == 200
    return _csrf_headers(client)


@pytest.fixture()
def s2_client(tmp_path: Path) -> Iterator[TestClient]:
    settings = Settings(
        app_api_key=SecretStr(TEST_KEY),
        tenant_id="stage2-tenant",
        database_url=f"sqlite:///{(tmp_path / 'stage2.sqlite3').as_posix()}",
        storage_path=tmp_path / "storage",
        model_path=tmp_path / "models" / "missing.npz",
        auto_create_schema=True,
        allowed_origins="http://testserver",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        yield client


def test_user_admin_status_revocation_and_tenant_governance(s2_client: TestClient) -> None:
    headers = _login_api_key(s2_client)

    roles_resp = s2_client.get("/api/v1/roles")
    assert roles_resp.status_code == 200
    role_names = {row["name"] for row in roles_resp.json()}
    assert {"plant_admin", "quality_engineer", "ml_engineer", "machine_operator"} <= role_names

    # Factory admin (via bootstrap roles) cannot assign platform_super_admin.
    esc_resp = s2_client.post(
        "/api/v1/users",
        json={
            "username": "bad.admin",
            "email": "bad@local",
            "display_name": "Bad Admin",
            "password": "LongSecurePassword!123",
            "roles": ["platform_super_admin"],
        },
        headers=headers,
    )
    assert esc_resp.status_code == 403

    create_qe = s2_client.post(
        "/api/v1/users",
        json={
            "username": "qe.alice",
            "email": "qe.alice@local",
            "display_name": "Alice QE",
            "password": "LongSecurePassword!123",
            "roles": ["quality_engineer"],
        },
        headers=headers,
    )
    assert create_qe.status_code == 201
    qe_user = create_qe.json()
    assert qe_user["status"] == "active"
    assert qe_user["roles"] == ["quality_engineer"]

    listed = s2_client.get("/api/v1/users")
    assert listed.status_code == 200
    assert any(u["username"] == "qe.alice" for u in listed.json())

    # Duplicate username blocked
    dup_resp = s2_client.post(
        "/api/v1/users",
        json={
            "username": "qe.alice",
            "email": "other@local",
            "display_name": "Dup",
            "password": "LongSecurePassword!123",
            "roles": ["machine_operator"],
        },
        headers=headers,
    )
    assert dup_resp.status_code == 409

    # Login as qe.alice in an isolated client
    with TestClient(s2_client.app) as alice_client:
        alice_headers = _login_user(alice_client, "qe.alice", "LongSecurePassword!123")
        assert alice_client.get("/api/v1/auth/session").json()["actor"] == "qe.alice"
        # QE lacks tenants:manage
        assert alice_client.get("/api/v1/tenants").status_code == 403
        # Disable user -> existing cookie must be immediately rejected with 401
        disable_resp = s2_client.post(
            f"/api/v1/users/{qe_user['id']}/status",
            json={"status": "disabled", "reason": "Transferred off site"},
            headers=headers,
        )
        assert disable_resp.status_code == 200
        assert disable_resp.json()["status"] == "disabled"
        assert alice_client.get("/api/v1/auth/session").status_code == 401
        # Reactivate verify login works again
        assert (
            s2_client.post(
                f"/api/v1/users/{qe_user['id']}/status",
                json={"status": "active", "reason": "Returned to duty"},
                headers=headers,
            ).status_code
            == 200
        )
        _ = alice_headers

    # Seed platform_super_admin directly in DB to verify tenant endpoints
    with cast(FastAPI, s2_client.app).state.session_factory.begin() as db:
        ensure_tenant_and_rbac(db, "stage2-tenant")
        super_role = db.scalar(select(Role).where(Role.name == "platform_super_admin"))
        assert super_role is not None
        super_user = UserAccount(
            tenant_id="stage2-tenant",
            username="super.root",
            email="super@local",
            display_name="Platform Super Admin",
            password_hash=hash_password("SuperAdminPass!9876"),
            status="active",
        )
        db.add(super_user)
        db.flush()
        db.add(
            UserRoleAssignment(
                tenant_id="stage2-tenant",
                user_id=super_user.id,
                role_id=super_role.id,
                assigned_by="system-bootstrap",
            )
        )

    with TestClient(s2_client.app) as super_client:
        super_headers = _login_user(super_client, "super.root", "SuperAdminPass!9876")
        t_create = super_client.post(
            "/api/v1/tenants",
            json={"id": "plant-beta", "name": "Plant Beta"},
            headers=super_headers,
        )
        assert t_create.status_code == 201
        assert t_create.json()["id"] == "plant-beta"
        assert super_client.post(
            "/api/v1/tenants",
            json={"id": "plant-beta", "name": "Dup Plant"},
            headers=super_headers,
        ).status_code == 409
        t_list = super_client.get("/api/v1/tenants")
        assert t_list.status_code == 200
        assert {"stage2-tenant", "plant-beta"} <= {row["id"] for row in t_list.json()}


def test_asset_delete_products_components_batches_and_maintenance(s2_client: TestClient) -> None:
    headers = _login_api_key(s2_client)

    assert (
        s2_client.post(
            "/api/v1/assets",
            json={"external_id": "PLANT-1", "name": "Main Plant", "asset_type": "plant"},
            headers=headers,
        ).status_code
        == 201
    )
    assert (
        s2_client.post(
            "/api/v1/assets",
            json={
                "external_id": "LINE-A",
                "name": "Stamping Line A",
                "asset_type": "line",
                "parent_external_id": "PLANT-1",
            },
            headers=headers,
        ).status_code
        == 201
    )
    assert (
        s2_client.post(
            "/api/v1/assets",
            json={"external_id": "TEMP-STN", "name": "Temp Station", "asset_type": "workstation"},
            headers=headers,
        ).status_code
        == 201
    )

    # Deleting parent while child exists must return 409
    assert (
        s2_client.delete("/api/v1/assets/PLANT-1", headers=headers).status_code == 409
    )
    # Deleting unreferenced asset succeeds
    assert (
        s2_client.delete("/api/v1/assets/TEMP-STN", headers=headers).status_code == 200
    )
    assert (
        s2_client.delete("/api/v1/assets/TEMP-STN", headers=headers).status_code == 404
    )

    # Product + interval overlap validation
    prod_resp = s2_client.post(
        "/api/v1/products",
        json={
            "product_code": "PN-700",
            "variant_code": "A",
            "revision": "1.0",
            "name": "Door Panel",
            "effective_from": "2026-01-01T00:00:00Z",
            "effective_to": "2026-06-01T00:00:00Z",
        },
        headers=headers,
    )
    assert prod_resp.status_code == 201
    product_id = prod_resp.json()["id"]

    # Overlapping window -> 409
    overlap_resp = s2_client.post(
        "/api/v1/products",
        json={
            "product_code": "PN-700",
            "variant_code": "A",
            "revision": "2.0",
            "name": "Door Panel Rev 2",
            "effective_from": "2026-05-01T00:00:00Z",
            "effective_to": "2026-12-01T00:00:00Z",
        },
        headers=headers,
    )
    assert overlap_resp.status_code == 409

    # Non-overlapping window -> 201
    next_prod = s2_client.post(
        "/api/v1/products",
        json={
            "product_code": "PN-700",
            "variant_code": "A",
            "revision": "2.0",
            "name": "Door Panel Rev 2",
            "effective_from": "2026-06-01T00:00:00Z",
        },
        headers=headers,
    )
    assert next_prod.status_code == 201
    assert len(s2_client.get("/api/v1/products").json()) == 2

    # Component with overlap check
    comp_resp = s2_client.post(
        f"/api/v1/products/{product_id}/components",
        json={
            "component_code": "HNG-01",
            "name": "Hinge Plate",
            "revision": "1.0",
            "effective_from": "2026-01-01T00:00:00Z",
        },
        headers=headers,
    )
    assert comp_resp.status_code == 201
    assert (
        s2_client.post(
            f"/api/v1/products/{product_id}/components",
            json={
                "component_code": "HNG-01",
                "name": "Hinge Plate R2",
                "revision": "2.0",
                "effective_from": "2026-02-01T00:00:00Z",
            },
            headers=headers,
        ).status_code
        == 409
    )
    assert len(s2_client.get(f"/api/v1/products/{product_id}/components").json()) == 1

    # Batch creation and transition
    batch_resp = s2_client.post(
        "/api/v1/batches",
        json={
            "asset_external_id": "LINE-A",
            "product_id": product_id,
            "batch_code": "BATCH-2026-001",
        },
        headers=headers,
    )
    assert batch_resp.status_code == 201
    batch_id = batch_resp.json()["id"]
    assert batch_resp.json()["status"] == "open"

    hold_resp = s2_client.post(
        f"/api/v1/batches/{batch_id}/status", json={"status": "on_hold"}, headers=headers
    )
    assert hold_resp.status_code == 200
    assert hold_resp.json()["status"] == "on_hold"
    close_resp = s2_client.post(
        f"/api/v1/batches/{batch_id}/status", json={"status": "closed"}, headers=headers
    )
    assert close_resp.status_code == 200
    assert close_resp.json()["ended_at"] is not None
    # Cannot transition out of closed
    assert (
        s2_client.post(
            f"/api/v1/batches/{batch_id}/status", json={"status": "open"}, headers=headers
        ).status_code
        == 409
    )

    # Maintenance records
    maint_resp = s2_client.post(
        "/api/v1/assets/LINE-A/maintenance-records",
        json={
            "source_system": "cmms",
            "source_id": "WO-101",
            "category": "calibration",
            "summary": "Replaced lighting ring and calibrated optical mount",
            "occurred_at": "2026-05-01T10:00:00Z",
            "ended_at": "2026-05-01T10:45:00Z",
        },
        headers=headers,
    )
    assert maint_resp.status_code == 201
    assert (
        len(s2_client.get("/api/v1/assets/LINE-A/maintenance-records").json()) == 1
    )
    assert s2_client.delete("/api/v1/assets/LINE-A", headers=headers).status_code == 409


def test_dataset_model_lifecycle_approval_sod_and_workflows(s2_client: TestClient) -> None:
    admin_headers = _login_api_key(s2_client)

    # Create distinct requester (ai_ml_engineer) and approver (quality_engineer)
    assert (
        s2_client.post(
            "/api/v1/users",
            json={
                "username": "ml.bob",
                "email": "bob@local",
                "display_name": "Bob ML",
                "password": "LongSecurePassword!123",
                "roles": ["ml_engineer"],
            },
            headers=admin_headers,
        ).status_code
        == 201
    )
    assert (
        s2_client.post(
            "/api/v1/users",
            json={
                "username": "qe.carol",
                "email": "carol@local",
                "display_name": "Carol QE",
                "password": "LongSecurePassword!123",
                "roles": ["quality_engineer"],
            },
            headers=admin_headers,
        ).status_code
        == 201
    )

    with TestClient(s2_client.app) as ml_client, TestClient(s2_client.app) as qe_client:
        ml_headers = _login_user(ml_client, "ml.bob", "LongSecurePassword!123")
        qe_headers = _login_user(qe_client, "qe.carol", "LongSecurePassword!123")

        # Dataset & version rights gate
        ds_resp = ml_client.post(
            "/api/v1/datasets",
            json={"name": "mvtec-bottle", "domain_stage": "benchmark", "description": "Bottle"},
            headers=ml_headers,
        )
        assert ds_resp.status_code == 201
        ds_id = ds_resp.json()["id"]

        manifest_sha = hashlib.sha256(b"manifest-v1").hexdigest()
        unreviewed_resp = ml_client.post(
            f"/api/v1/datasets/{ds_id}/versions",
            json={
                "version": "1.0.0",
                "source_url": "https://example.org/mvtec",
                "license_id": "CC-BY-NC-SA-4.0",
                "rights_reference": "https://example.org/license",
                "rights_reviewed": False,
                "acquisition_date": "2026-05-01",
                "manifest_sha256": manifest_sha,
                "image_count": 20,
                "normal_count": 15,
                "anomaly_count": 5,
            },
            headers=ml_headers,
        )
        assert unreviewed_resp.status_code == 422

        dsv_resp = ml_client.post(
            f"/api/v1/datasets/{ds_id}/versions",
            json={
                "version": "1.0.0",
                "source_url": "https://example.org/mvtec",
                "license_id": "CC-BY-NC-SA-4.0",
                "rights_reference": "https://example.org/license",
                "rights_reviewed": True,
                "acquisition_date": "2026-05-01",
                "manifest_sha256": manifest_sha,
                "image_count": 20,
                "normal_count": 15,
                "anomaly_count": 5,
                "split_counts": {"train": 10, "val": 5, "test": 5},
            },
            headers=ml_headers,
        )
        assert dsv_resp.status_code == 201
        dsv_id = dsv_resp.json()["id"]

        # Register model & version
        model_resp = ml_client.post(
            "/api/v1/models",
            json={"name": "bottle-mad-v1", "task_type": "anomaly", "product_code": "PN-100"},
            headers=ml_headers,
        )
        assert model_resp.status_code == 201
        model_id = model_resp.json()["id"]

        artifact_sha = hashlib.sha256(b"artifact-bytes").hexdigest()
        mv_resp = ml_client.post(
            f"/api/v1/models/{model_id}/versions",
            json={
                "dataset_version_id": dsv_id,
                "version": "0.1.0",
                "artifact_path": "models/bottle-mad-0.1.0.npz",
                "artifact_sha256": artifact_sha,
                "metrics": {"roc_auc": 0.91},
                "intended_use": "Advisory screening for bottle cap anomalies",
                "limitations": "Calibrated only on diffused lighting setup",
            },
            headers=ml_headers,
        )
        assert mv_resp.status_code == 201
        mv_id = mv_resp.json()["id"]

        # Draft -> evaluated
        eval_resp = ml_client.post(
            f"/api/v1/models/{model_id}/versions/{mv_id}/transition",
            json={"target_status": "evaluated"},
            headers=ml_headers,
        )
        assert eval_resp.status_code == 200
        assert eval_resp.json()["status"] == "evaluated"

        # Request approval as ml.bob
        appr_req = ml_client.post(
            "/api/v1/approvals",
            json={
                "target_type": "model_version",
                "target_id": mv_id,
                "artifact_sha256": artifact_sha,
                "scope_summary": "Bottle cap anomaly detector 0.1.0",
                "reason": "Passed val ROC-AUC 0.91 threshold",
            },
            headers=ml_headers,
        )
        assert appr_req.status_code == 201
        appr_id = appr_req.json()["id"]

        # Even qe.carol cannot approve if hash mismatches
        bad_hash = hashlib.sha256(b"tampered").hexdigest()
        assert (
            qe_client.post(
                f"/api/v1/approvals/{appr_id}/decide",
                json={
                    "decision": "approved",
                    "artifact_sha256": bad_hash,
                    "decision_reason": "Trying mismatched hash",
                },
                headers=qe_headers,
            ).status_code
            == 409
        )

        # SoD: requestor cannot self-approve even using bootstrap API key? Wait - ml.bob lacks
        # approvals:decide anyway; verify an admin-requested approval cannot be self-decided!
        # Let qe.carol request an approval and try to self-decide -> 403 SoD!
        self_appr = qe_client.post(
            "/api/v1/approvals",
            json={
                "target_type": "model_version",
                "target_id": mv_id,
                "artifact_sha256": artifact_sha,
                "scope_summary": "Self-requested approval",
                "reason": "Testing SoD guard",
            },
            headers=qe_headers,
        )
        assert self_appr.status_code == 201
        self_dec = qe_client.post(
            f"/api/v1/approvals/{self_appr.json()['id']}/decide",
            json={
                "decision": "approved",
                "artifact_sha256": artifact_sha,
                "decision_reason": "Attempting self-approval",
            },
            headers=qe_headers,
        )
        assert self_dec.status_code == 403
        assert "Segregation of duties" in self_dec.json()["detail"]

        # qe.carol legitimately approves ml.bob's request
        good_dec = qe_client.post(
            f"/api/v1/approvals/{appr_id}/decide",
            json={
                "decision": "approved",
                "artifact_sha256": artifact_sha,
                "decision_reason": "Verified ROC-AUC and evidence overlay quality",
            },
            headers=qe_headers,
        )
        assert good_dec.status_code == 200
        assert good_dec.json()["approver_actor"] == "qe.carol"

        # ml.bob lacks models:approve -> 403 on approved transition
        assert (
            ml_client.post(
                f"/api/v1/models/{model_id}/versions/{mv_id}/transition",
                json={"target_status": "approved", "approval_id": appr_id},
                headers=ml_headers,
            ).status_code
            == 403
        )

        # qe.carol transitions evaluated -> approved -> deployed
        assert (
            qe_client.post(
                f"/api/v1/models/{model_id}/versions/{mv_id}/transition",
                json={"target_status": "approved", "approval_id": appr_id},
                headers=qe_headers,
            ).status_code
            == 200
        )
        dep_resp = qe_client.post(
            f"/api/v1/models/{model_id}/versions/{mv_id}/transition",
            json={"target_status": "deployed"},
            headers=qe_headers,
        )
        assert dep_resp.status_code == 200
        assert dep_resp.json()["status"] == "deployed"

        # Workflows, executions, notifications, reviews, and inspection reports
        assert (
            s2_client.post(
                "/api/v1/assets",
                json={
                    "external_id": "STN-RPT",
                    "name": "Report Station",
                    "asset_type": "workstation",
                },
                headers=admin_headers,
            ).status_code
            == 201
        )
        insp = s2_client.post(
            "/api/v1/inspections",
            data={
                "asset_external_id": "STN-RPT",
                "source_id": "obs-rpt-1",
                "product_code": "PN-100",
                "batch_id": "B-1",
            },
            files={"image": ("frame.png", _png_bytes(), "image/png")},
            headers=admin_headers,
        )
        assert insp.status_code == 201
        insp_id = insp.json()["id"]

        rev = qe_client.post(
            f"/api/v1/inspections/{insp_id}/reviews",
            json={"disposition": "escalation_requested", "reason": "Requires root-cause check"},
            headers=qe_headers,
        )
        assert rev.status_code == 201
        reviews_list = qe_client.get(f"/api/v1/inspections/{insp_id}/reviews")
        assert reviews_list.status_code == 200
        assert len(reviews_list.json()) == 1

        wf = qe_client.post(
            "/api/v1/workflows",
            json={
                "name": "Defect Escalation",
                "entity_type": "investigation",
                "escalation_minutes": 30,
            },
            headers=qe_headers,
        )
        assert wf.status_code == 201
        wf_id = wf.json()["id"]

        wf_exec = qe_client.post(
            "/api/v1/workflow-executions",
            json={
                "workflow_id": wf_id,
                "target_type": "inspection",
                "target_id": insp_id,
                "title": "Investigate STN-RPT anomaly",
                "priority": "high",
                "assignee_username": "qe.carol",
            },
            headers=qe_headers,
        )
        assert wf_exec.status_code == 201
        exec_id = wf_exec.json()["id"]
        assert wf_exec.json()["status"] == "assigned"

        # Transition assigned -> escalated (generates second notification)
        esc = qe_client.post(
            f"/api/v1/workflow-executions/{exec_id}/transition",
            json={"target_status": "escalated", "reason": "Repeat surface scuff on frame 2"},
            headers=qe_headers,
        )
        assert esc.status_code == 200
        assert esc.json()["status"] == "escalated"

        notes = qe_client.get("/api/v1/notifications").json()
        assert len(notes) >= 2
        ack = qe_client.post(
            f"/api/v1/notifications/{notes[0]['id']}/acknowledge", headers=qe_headers
        )
        assert ack.status_code == 200
        assert ack.json()["delivery_status"] == "acknowledged"

        # Filtered audit events
        filtered_audits = qe_client.get(
            f"/api/v1/audit-events?action=approval.approved&actor=qe.carol&target_id={appr_id}"
        )
        assert filtered_audits.status_code == 200
        assert len(filtered_audits.json()) == 1

        # Reconciled inspection report
        rpt = qe_client.get("/api/v1/reports/inspections")
        assert rpt.status_code == 200
        rpt_body = rpt.json()
        assert rpt_body["total_inspections"] == 1
        assert rpt_body["by_status"] == {"not_evaluated": 1}
        assert rpt_body["total_reviews"] == 1
        assert rpt_body["reviews_by_disposition"] == {"escalation_requested": 1}
        assert rpt_body["unresolved_inspections"] == 1
        assert rpt_body["open_investigations"] == 1
