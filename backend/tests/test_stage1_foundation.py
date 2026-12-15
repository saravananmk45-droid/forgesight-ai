"""Stage 1 foundation tests: schema separation, Alembic, RBAC, hierarchy, lineage, isolation."""

from io import BytesIO
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.exc import IntegrityError

from alembic import command
from forgesight.api import create_app
from forgesight.config import Settings
from forgesight.models import (
    AIModel,
    Approval,
    Asset,
    Component,
    Dataset,
    DatasetVersion,
    ModelVersion,
    Notification,
    Product,
    ProductionBatch,
    Role,
    UserAccount,
    UserRoleAssignment,
    Workflow,
    WorkflowExecution,
)
from forgesight.rbac import ensure_tenant_and_rbac
from forgesight.security import CSRF_COOKIE_NAME, CSRF_HEADER_NAME, hash_password, verify_password

TEST_KEY = "test-only-secret-0123456789abcdef0123456789"


def _migrated_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tenant_id: str) -> Settings:
    db_path = tmp_path / f"{tenant_id}.sqlite3"
    db_url = f"sqlite:///{db_path.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("DATABASE_URL_UNPOOLED", db_url)
    alembic_cfg = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(alembic_cfg, "head")
    return Settings(
        app_api_key=SecretStr(TEST_KEY),
        tenant_id=tenant_id,
        database_url=db_url,
        storage_path=tmp_path / f"storage-{tenant_id}",
        model_path=tmp_path / f"models-{tenant_id}" / "current.npz",
        auto_create_schema=False,
        auth_rate_limit_max_attempts=3,
        auth_rate_limit_window_seconds=60,
        allowed_origins="http://testserver",
    )


def _create_user(
    settings: Settings,
    *,
    username: str,
    password: str,
    role_name: str,
    status: str = "active",
) -> str:
    engine = create_engine(settings.database_url)
    try:
        from sqlalchemy.orm import sessionmaker

        factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
        with factory.begin() as session:
            ensure_tenant_and_rbac(session, settings.tenant_id)
            role = session.scalar(select(Role).where(Role.name == role_name))
            assert role is not None
            user = UserAccount(
                tenant_id=settings.tenant_id,
                username=username,
                email=f"{username}@example.invalid",
                display_name=f"User {username}",
                password_hash=hash_password(password),
                status=status,
            )
            session.add(user)
            session.flush()
            session.add(
                UserRoleAssignment(
                    tenant_id=settings.tenant_id,
                    user_id=user.id,
                    role_id=role.id,
                    assigned_by="pytest",
                )
            )
            return user.id
    finally:
        engine.dispose()


def _png_bytes() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (24, 24), (90, 110, 120)).save(buf, format="PNG")
    return buf.getvalue()


def test_default_startup_does_not_implicitly_create_schema(tmp_path: Path) -> None:
    db_path = tmp_path / "empty.sqlite3"
    settings = Settings(
        app_api_key=SecretStr(TEST_KEY),
        tenant_id="test-tenant",
        database_url=f"sqlite:///{db_path.as_posix()}",
        storage_path=tmp_path / "storage",
        model_path=tmp_path / "models" / "current.npz",
        allowed_origins="http://testserver",
    )
    assert settings.auto_create_schema is False
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/v1/health").status_code == 200
    engine = create_engine(settings.database_url)
    try:
        assert inspect(engine).get_table_names() == []
    finally:
        engine.dispose()


def test_production_rejects_auto_create_schema() -> None:
    with pytest.raises(ValueError, match="AUTO_CREATE_SCHEMA must be false in production"):
        Settings(
            app_api_key=SecretStr(TEST_KEY),
            app_env="production",
            auto_create_schema=True,
            database_url="postgresql+psycopg://app:secret@db.example/forgesight?sslmode=require",
            allowed_origins="https://forge.example",
        )


def test_stage1_alembic_roundtrip_covers_all_new_tables_and_columns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "stage1-roundtrip.sqlite3"
    db_url = f"sqlite:///{db_path.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("DATABASE_URL_UNPOOLED", db_url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))

    command.upgrade(config, "head")
    engine = create_engine(db_url)
    try:
        insp = inspect(engine)
        tables = set(insp.get_table_names())
        expected = {
            "tenants",
            "roles",
            "permissions",
            "role_permissions",
            "user_accounts",
            "user_role_assignments",
            "products",
            "components",
            "production_batches",
            "maintenance_records",
            "datasets",
            "dataset_versions",
            "ai_models",
            "model_versions",
            "workflows",
            "workflow_executions",
            "approvals",
            "notifications",
            "process_fingerprints",
            "investigation_packets",
            "quality_memory_entries",
        }
        assert expected <= tables
        asset_cols = {col["name"] for col in insp.get_columns("assets")}
        assert {"parent_id", "lifecycle_status"} <= asset_cols
        pred_cols = {col["name"] for col in insp.get_columns("predictions")}
        assert {"model_version_id", "artifact_sha256", "dataset_manifest_sha256"} <= pred_cols

        command.downgrade(config, "base")
        assert set(inspect(engine).get_table_names()) <= {"alembic_version"}

        command.upgrade(config, "head")
        assert expected <= set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def test_scrypt_password_hashing_and_user_rbac_and_audit_actor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    digest = hash_password("StrongPass-2026!")
    assert verify_password("StrongPass-2026!", digest) is True
    assert verify_password("WrongPass", digest) is False

    settings = _migrated_settings(tmp_path, monkeypatch, "tenant-a")
    _create_user(
        settings,
        username="op.alice",
        password="AlicePassword123!",
        role_name="machine_operator",
    )
    _create_user(
        settings, username="admin.bob", password="BobPassword123!", role_name="plant_admin"
    )
    _create_user(
        settings, username="auditor.eve", password="EvePassword123!", role_name="compliance_auditor"
    )

    with TestClient(create_app(settings)) as client:
        # Admin logs in and creates hierarchical Plant -> Workstation
        res = client.post(
            "/api/v1/auth/login",
            json={"username": "admin.bob", "password": "BobPassword123!"},
        )
        assert res.status_code == 200
        client.headers[CSRF_HEADER_NAME] = client.cookies.get(CSRF_COOKIE_NAME) or ""
        session_info = client.get("/api/v1/auth/session").json()
        assert session_info["actor"] == "admin.bob"
        assert "plant_admin" in session_info["roles"]

        plant = client.post(
            "/api/v1/assets",
            json={"external_id": "PLANT-1", "name": "Plant 1", "asset_type": "plant"},
        )
        assert plant.status_code == 201
        ws = client.post(
            "/api/v1/assets",
            json={
                "external_id": "WS-1",
                "name": "Station 1",
                "asset_type": "workstation",
                "parent_external_id": "PLANT-1",
            },
        )
        assert ws.status_code == 201
        assert ws.json()["parent_id"] == plant.json()["id"]

        # Operator logs in: cannot create assets (403), CAN upload inspection & measure
        client.post("/api/v1/auth/logout")
        res_op = client.post(
            "/api/v1/auth/login",
            json={"username": "op.alice", "password": "AlicePassword123!"},
        )
        assert res_op.status_code == 200
        client.headers[CSRF_HEADER_NAME] = client.cookies.get(CSRF_COOKIE_NAME) or ""
        denied_asset = client.post(
            "/api/v1/assets",
            json={"external_id": "WS-2", "name": "Unauthorized"},
        )
        assert denied_asset.status_code == 403

        upload = client.post(
            "/api/v1/inspections",
            data={
                "asset_external_id": "WS-1",
                "source_id": "CAM-100",
                "product_code": "PART-A",
                "batch_id": "LOT-1",
            },
            files={"image": ("part.png", _png_bytes(), "image/png")},
        )
        assert upload.status_code == 201

        # Auditor logs in: can read audit events and confirm real actor attribution (not hardcoded!)
        client.post("/api/v1/auth/logout")
        res_aud = client.post(
            "/api/v1/auth/login",
            json={"username": "auditor.eve", "password": "EvePassword123!"},
        )
        assert res_aud.status_code == 200
        client.headers[CSRF_HEADER_NAME] = client.cookies.get(CSRF_COOKIE_NAME) or ""
        denied_review = client.post(
            f"/api/v1/inspections/{upload.json()['id']}/reviews",
            json={"disposition": "inconclusive", "reason": "Auditor cannot review"},
        )
        assert denied_review.status_code == 403

        audits = client.get("/api/v1/audit-events").json()
        by_action = {ev["action"]: ev["actor"] for ev in audits}
        assert by_action["asset.created"] == "admin.bob"
        assert by_action["inspection.created"] == "op.alice"


def test_login_rate_limiter_blocks_repeated_failures_and_disabled_users(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _migrated_settings(tmp_path, monkeypatch, "tenant-rl")
    _create_user(
        settings,
        username="disabled.user",
        password="DisabledPass123!",
        role_name="machine_operator",
        status="disabled",
    )
    with TestClient(create_app(settings)) as client:
        for _ in range(3):
            res = client.post(
                "/api/v1/auth/login",
                json={"username": "disabled.user", "password": "DisabledPass123!"},
            )
            assert res.status_code == 401
        blocked = client.post(
            "/api/v1/auth/login",
            json={"username": "disabled.user", "password": "DisabledPass123!"},
        )
        assert blocked.status_code == 429
        assert "Retry-After" in blocked.headers


def test_hierarchical_parent_delete_blocked_and_lineage_models_persist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _migrated_settings(tmp_path, monkeypatch, "tenant-lineage")
    engine = create_engine(settings.database_url)
    from sqlalchemy import event
    from sqlalchemy.orm import sessionmaker

    @event.listens_for(engine, "connect")
    def fk_on(dbapi_conn: object, _rec: object) -> None:
        cur = dbapi_conn.cursor()  # type: ignore[attr-defined]
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    try:
        with factory.begin() as session:
            ensure_tenant_and_rbac(session, "tenant-lineage")
            parent = Asset(
                tenant_id="tenant-lineage", external_id="P-1", name="Line 1", asset_type="line"
            )
            session.add(parent)
            session.flush()
            child = Asset(
                tenant_id="tenant-lineage",
                parent_id=parent.id,
                external_id="WS-1",
                name="Station 1",
                asset_type="workstation",
            )
            session.add(child)

            product = Product(
                tenant_id="tenant-lineage",
                product_code="P-100",
                variant_code="V1",
                revision="1",
                name="Part 100",
            )
            session.add(product)
            session.flush()
            session.add(
                Component(
                    tenant_id="tenant-lineage",
                    product_id=product.id,
                    component_code="C-1",
                    name="Bolt",
                    revision="1",
                )
            )
            session.add(
                ProductionBatch(
                    tenant_id="tenant-lineage",
                    asset_id=child.id,
                    product_id=product.id,
                    batch_code="B-001",
                )
            )
            ds = Dataset(tenant_id="tenant-lineage", name="VisA-Subset", created_by="ml.eng")
            session.add(ds)
            session.flush()
            dsv = DatasetVersion(
                tenant_id="tenant-lineage",
                dataset_id=ds.id,
                version="1.0",
                source_url="https://example.invalid/visa",
                license_id="CC-BY-4.0",
                rights_reference="Approved-001",
                rights_reviewed=True,
                acquisition_date="2026-12-11",
                manifest_sha256="a" * 64,
                created_by="ml.eng",
            )
            session.add(dsv)
            session.flush()
            model = AIModel(
                tenant_id="tenant-lineage", name="VisA-MAD", asset_id=child.id, created_by="ml.eng"
            )
            session.add(model)
            session.flush()
            mv = ModelVersion(
                tenant_id="tenant-lineage",
                ai_model_id=model.id,
                dataset_version_id=dsv.id,
                version="v1",
                artifact_path="models/v1.npz",
                artifact_sha256="b" * 64,
                intended_use="Research",
                limitations="Fixed view",
                created_by="ml.eng",
            )
            session.add(mv)
            wf = Workflow(
                tenant_id="tenant-lineage", name="Anomaly Triage", entity_type="inspection"
            )
            session.add(wf)
            session.flush()
            session.add(
                WorkflowExecution(
                    tenant_id="tenant-lineage",
                    workflow_id=wf.id,
                    target_type="inspection",
                    target_id="insp-1",
                    title="Review anomaly",
                    created_by="op.alice",
                )
            )
            session.add(
                Approval(
                    tenant_id="tenant-lineage",
                    target_type="model_version",
                    target_id=mv.id,
                    artifact_sha256=mv.artifact_sha256,
                    scope_summary="WS-1 / P-100",
                    reason="Promote evaluated model",
                    requested_by="ml.eng",
                )
            )
            session.add(
                Notification(
                    tenant_id="tenant-lineage",
                    event_type="workflow.assigned",
                    target_id="insp-1",
                    message="Assigned for review",
                )
            )

        with pytest.raises(IntegrityError):
            with factory.begin() as session:
                p = session.scalar(select(Asset).where(Asset.external_id == "P-1"))
                assert p is not None
                session.delete(p)
    finally:
        engine.dispose()
