"""Seed an isolated local demonstration SQLite database with clearly labeled [DEMO] data."""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path

from alembic import command
from alembic.config import Config
from forgesight.config import Settings
from forgesight.models import (
    Asset,
    AuditEvent,
    Inspection,
    Prediction,
    ProcessMeasurement,
    ProcessMeasurementAssociation,
    Product,
    ProductionBatch,
    Review,
    Role,
    UserAccount,
    UserRoleAssignment,
)
from forgesight.rbac import ensure_tenant_and_rbac
from forgesight.security import hash_password
from forgesight.services.bootstrap_seed import seed_root_super_admin
from PIL import Image
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DEMO_DIR = ROOT / "storage-demo"
DEMO_TENANT_ID = "demo-plant-local"


def _demo_png(color: tuple[int, int, int]) -> bytes:
    stream = BytesIO()
    Image.new("RGB", (64, 64), color).save(stream, format="PNG")
    return stream.getvalue()


def seed_demo(demo_dir: Path, *, reset: bool = False) -> dict[str, str]:
    resolved_dir = demo_dir.resolve()
    if resolved_dir == (ROOT / "storage").resolve():
        raise ValueError("Demo seed refuses to write into primary storage/; use storage-demo/")
    if reset and resolved_dir.exists():
        shutil.rmtree(resolved_dir)
    resolved_dir.mkdir(parents=True, exist_ok=True)
    db_path = resolved_dir / "forgesight-demo.db"
    media_root = resolved_dir / "media"
    media_root.mkdir(parents=True, exist_ok=True)
    db_url = f"sqlite:///{db_path.as_posix()}"

    os.environ["DATABASE_URL"] = db_url
    os.environ["DATABASE_URL_UNPOOLED"] = db_url
    alembic_cfg = Config(str(ROOT / "backend" / "alembic.ini"))
    command.upgrade(alembic_cfg, "head")

    engine = create_engine(db_url)
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    try:
        with session_factory.begin() as session:
            seed_root_super_admin(
                session,
                Settings(
                    app_api_key="demo-seed-placeholder-secret-0123456789abcdef",  # type: ignore[arg-type]
                    tenant_id=DEMO_TENANT_ID,
                    database_url=db_url,
                ),
            )
            ensure_tenant_and_rbac(
                session, DEMO_TENANT_ID, tenant_name="[DEMO] Local Assembly Plant"
            )
            roles: dict[str, Role] = {
                role.name: role for role in session.scalars(select(Role)).all()
            }
            existing_user = session.scalar(
                select(UserAccount).where(
                    UserAccount.tenant_id == DEMO_TENANT_ID,
                    UserAccount.username == "demo.quality",
                )
            )
            if existing_user is not None:
                return {"database": str(db_path), "status": "already_seeded"}

            demo_users = [
                ("demo.admin", "demo-admin@example.invalid", "[DEMO] Factory Admin", "plant_admin"),
                (
                    "demo.quality",
                    "demo-quality@example.invalid",
                    "[DEMO] Quality Engineer",
                    "quality_engineer",
                ),
                ("demo.operator", "demo-operator@example.invalid", "[DEMO] Line Operator", "machine_operator"),
                ("demo.auditor", "demo-auditor@example.invalid", "[DEMO] Internal Auditor", "compliance_auditor"),
            ]
            for username, email, display_name, role_name in demo_users:
                user = UserAccount(
                    tenant_id=DEMO_TENANT_ID,
                    username=username,
                    email=email,
                    display_name=display_name,
                    password_hash=hash_password("DemoOnly-LocalPass-2026!"),
                    status="active",
                )
                session.add(user)
                session.flush()
                session.add(
                    UserRoleAssignment(
                        tenant_id=DEMO_TENANT_ID,
                        user_id=user.id,
                        role_id=roles[role_name].id,
                        assigned_by="demo-seed-script",
                    )
                )

            plant = Asset(
                tenant_id=DEMO_TENANT_ID,
                external_id="DEMO-PLANT-01",
                name="[DEMO] Powertrain Stamping & Assembly",
                asset_type="plant",
            )
            session.add(plant)
            session.flush()
            line = Asset(
                tenant_id=DEMO_TENANT_ID,
                parent_id=plant.id,
                external_id="DEMO-LINE-A",
                name="[DEMO] Stamping Line A",
                asset_type="line",
            )
            session.add(line)
            session.flush()
            station = Asset(
                tenant_id=DEMO_TENANT_ID,
                parent_id=line.id,
                external_id="DEMO-WS-STAMP-01",
                name="[DEMO] Press Exit Camera Station",
                asset_type="workstation",
            )
            session.add(station)
            session.flush()

            product = Product(
                tenant_id=DEMO_TENANT_ID,
                product_code="DEMO-BRACKET-A",
                variant_code="STD",
                revision="1.0",
                name="[DEMO] Stamped Mounting Bracket",
            )
            session.add(product)
            session.flush()
            batch = ProductionBatch(
                tenant_id=DEMO_TENANT_ID,
                asset_id=station.id,
                product_id=product.id,
                batch_code="DEMO-LOT-2026-001",
                source_system="demo-mes",
            )
            session.add(batch)

            now = datetime.now(UTC)
            img_bytes = _demo_png((115, 125, 130))
            digest = hashlib.sha256(img_bytes).hexdigest()
            rel_key = f"tenants/{DEMO_TENANT_ID}/inspections/demo-sample-01.png"
            img_path = media_root / rel_key
            img_path.parent.mkdir(parents=True, exist_ok=True)
            img_path.write_bytes(img_bytes)

            inspection = Inspection(
                tenant_id=DEMO_TENANT_ID,
                asset_id=station.id,
                source_id="DEMO-OBS-0001",
                product_code="DEMO-BRACKET-A",
                batch_id="DEMO-LOT-2026-001",
                image_key=rel_key,
                image_sha256=digest,
                image_width=64,
                image_height=64,
                status="not_evaluated",
            )
            session.add(inspection)
            session.flush()
            session.add(
                Prediction(
                    inspection_id=inspection.id,
                    model_version="none",
                    status="not_evaluated",
                )
            )
            measurement = ProcessMeasurement(
                tenant_id=DEMO_TENANT_ID,
                asset_id=station.id,
                source_system="demo-plc",
                source_id="DEMO-PLC-0001",
                parameter="press_force",
                value_raw="245.50",
                unit="kN",
                observed_at_raw=(now - timedelta(minutes=2)).isoformat().replace("+00:00", "Z"),
                observed_at=now - timedelta(minutes=2),
                quality_flag="valid",
                arrival_status="in_order",
            )
            session.add(measurement)
            session.flush()
            session.add(
                ProcessMeasurementAssociation(
                    tenant_id=DEMO_TENANT_ID,
                    inspection_id=inspection.id,
                    measurement_id=measurement.id,
                    basis="operator_asserted",
                    reason="[DEMO] Sample operator-asserted link for local walkthrough",
                    actor="demo.operator",
                    status="active",
                )
            )
            session.add(
                Review(
                    inspection_id=inspection.id,
                    disposition="inconclusive",
                    reason="[DEMO] Sample demonstration review record",
                    reviewer="demo.quality",
                )
            )
            session.add(
                AuditEvent(
                    tenant_id=DEMO_TENANT_ID,
                    actor="demo-seed-script",
                    action="demo.workspace.seeded",
                    target_id=DEMO_TENANT_ID,
                )
            )
    finally:
        engine.dispose()
    return {"database": str(db_path), "media_dir": str(media_root), "status": "seeded"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo-dir", type=Path, default=DEFAULT_DEMO_DIR)
    parser.add_argument("--reset", action="store_true")
    args = parser.parse_args()
    result = seed_demo(args.demo_dir, reset=args.reset)
    print(result)


if __name__ == "__main__":
    main()
