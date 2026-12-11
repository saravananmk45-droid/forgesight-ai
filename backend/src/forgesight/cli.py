"""Command-line tools for dataset validation and fixed-view baseline experiments."""

import argparse
import json
from pathlib import Path

from forgesight.backup import (
    BackupError,
    create_local_backup,
    restore_local_backup,
    verify_local_backup,
)
from forgesight.ml.baseline import BaselineModel, train_baseline, train_patch_model
from forgesight.ml.dataset import DatasetValidationError, validate_dataset
from forgesight.ml.evaluation import (
    benchmark_cpu_inference,
    evaluate_folders,
    evaluate_manifest,
)


def main() -> None:
    parser = argparse.ArgumentParser(prog="forgesight")
    subparsers = parser.add_subparsers(dest="command", required=True)

    train = subparsers.add_parser(
        "train-baseline", help="Fit the fixed-view M1 baseline from authorized normal images"
    )
    train.add_argument("--input-dir", type=Path, required=True)
    train.add_argument("--model-path", type=Path, required=True)
    train.add_argument("--product-code", required=True)
    train.add_argument("--asset-id", required=True)
    train.add_argument("--source-description", required=True)
    train.add_argument("--rights-reference", required=True)
    train.add_argument("--dataset-name", required=True)
    train.add_argument("--source-url", required=True)
    train.add_argument("--dataset-version", required=True)
    train.add_argument("--license-id", required=True)
    train.add_argument(
        "--acquisition-date", required=True, help="Dataset acquisition date YYYY-MM-DD"
    )
    train.add_argument("--rights-reviewed", action="store_true")

    dataset = subparsers.add_parser(
        "dataset-validate",
        help=("Validate a split/label image dataset and write a provenance manifest"),
    )
    dataset.add_argument("--dataset-dir", type=Path, required=True)
    dataset.add_argument("--manifest", type=Path, required=True)
    dataset.add_argument("--rights-reference", required=True)
    dataset.add_argument("--dataset-name", required=True)
    dataset.add_argument("--source-url", required=True)
    dataset.add_argument("--dataset-version", required=True)
    dataset.add_argument("--license-id", required=True)
    dataset.add_argument("--acquisition-date", required=True)
    dataset.add_argument("--rights-reviewed", action="store_true")

    evaluate = subparsers.add_parser(
        "evaluate-baseline", help="Evaluate the active baseline on separate labeled folders"
    )
    evaluate.add_argument("--model-path", type=Path, required=True)
    evaluate.add_argument("--normal-dir", type=Path, required=True)
    evaluate.add_argument("--anomaly-dir", type=Path, required=True)
    evaluate.add_argument("--product-code", required=True)
    evaluate.add_argument("--asset-id", required=True)
    evaluate.add_argument("--rights-reference", required=True)
    evaluate.add_argument("--dataset-name", required=True)
    evaluate.add_argument("--source-url", required=True)
    evaluate.add_argument("--dataset-version", required=True)
    evaluate.add_argument("--license-id", required=True)
    evaluate.add_argument("--acquisition-date", required=True)
    evaluate.add_argument("--rights-reviewed", action="store_true")
    evaluate.add_argument("--output", type=Path, required=True)

    backup = subparsers.add_parser(
        "backup-local", help="Create a consistent SQLite and local storage backup"
    )
    backup.add_argument("--database-url", required=True)
    backup.add_argument("--storage-path", type=Path, required=True)
    backup.add_argument("--output", type=Path, required=True)

    verify_backup = subparsers.add_parser(
        "verify-local-backup", help="Verify backup hashes and SQLite integrity"
    )
    verify_backup.add_argument("--archive", type=Path, required=True)

    restore_backup = subparsers.add_parser(
        "restore-local-backup", help="Restore a verified backup into a new directory"
    )
    restore_backup.add_argument("--archive", type=Path, required=True)
    restore_backup.add_argument("--target-dir", type=Path, required=True)

    train_patch = subparsers.add_parser(
        "train-patch", help="Fit calibrated CPU patch-stat-cpu-v2 model on authorized images"
    )
    train_patch.add_argument("--input-dir", type=Path, required=True)
    train_patch.add_argument("--val-normal-dir", type=Path, required=False, default=None)
    train_patch.add_argument("--target-fpr", type=float, default=0.05)
    train_patch.add_argument("--model-path", type=Path, required=True)
    train_patch.add_argument("--product-code", required=True)
    train_patch.add_argument("--asset-id", required=True)
    train_patch.add_argument("--source-description", required=True)
    train_patch.add_argument("--rights-reference", required=True)
    train_patch.add_argument("--dataset-name", required=True)
    train_patch.add_argument("--source-url", required=True)
    train_patch.add_argument("--dataset-version", required=True)
    train_patch.add_argument("--license-id", required=True)
    train_patch.add_argument("--acquisition-date", required=True)
    train_patch.add_argument("--rights-reviewed", action="store_true")

    eval_manifest = subparsers.add_parser(
        "evaluate-manifest",
        help="Evaluate an artifact on a validated manifest split with slice & leakage guards",
    )
    eval_manifest.add_argument("--model-path", type=Path, required=True)
    eval_manifest.add_argument("--manifest", type=Path, required=True)
    eval_manifest.add_argument("--dataset-dir", type=Path, required=True)
    eval_manifest.add_argument("--product-code", required=True)
    eval_manifest.add_argument("--asset-id", required=True)
    eval_manifest.add_argument("--split", default="test")
    eval_manifest.add_argument("--rights-reviewed", action="store_true")
    eval_manifest.add_argument("--output", type=Path, required=True)

    bench = subparsers.add_parser(
        "benchmark-inference", help="Benchmark local CPU inference latency and memory"
    )
    bench.add_argument("--model-path", type=Path, required=True)
    bench.add_argument("--sample-dir", type=Path, required=True)
    bench.add_argument("--product-code", required=True)
    bench.add_argument("--asset-id", required=True)
    bench.add_argument("--iterations", type=int, default=15)

    args = parser.parse_args()
    rights_gated_commands = {
        "train-baseline",
        "train-patch",
        "dataset-validate",
        "evaluate-baseline",
        "evaluate-manifest",
    }
    if args.command in rights_gated_commands and not args.rights_reviewed:
        parser.error(
            "Review data rights before model use; pass --rights-reviewed only after review"
        )

    if args.command == "backup-local":
        try:
            result = create_local_backup(args.database_url, args.storage_path, args.output)
        except (BackupError, OSError) as exc:
            parser.error(str(exc))
        print(json.dumps(result, indent=2))
    elif args.command == "verify-local-backup":
        try:
            result = verify_local_backup(args.archive)
        except (BackupError, OSError) as exc:
            parser.error(str(exc))
        print(json.dumps(result, indent=2))
    elif args.command == "restore-local-backup":
        try:
            result = restore_local_backup(args.archive, args.target_dir)
        except (BackupError, OSError) as exc:
            parser.error(str(exc))
        print(json.dumps(result, indent=2))
    elif args.command == "train-baseline":
        input_dir = args.input_dir.resolve()
        if not input_dir.is_dir():
            parser.error("Training input directory does not exist or is not a directory")
        if input_dir.name.lower() not in {"normal", "good"}:
            parser.error(
                "Training input directory must be named normal or good"
            )
        if input_dir.parent.name.lower() not in {"train", "training"}:
            parser.error(
                "Training input must be under a train or training split; "
                "held-out data must not be used for fitting"
            )
        paths = sorted(
            path
            for path in input_dir.iterdir()
            if path.is_file() and path.suffix.lower() in {".png", ".jpg", ".jpeg", ".bmp", ".webp"}
        )
        try:
            metadata = train_baseline(
                paths,
                args.model_path,
                product_code=args.product_code,
                asset_external_id=args.asset_id,
                source_description=args.source_description,
                rights_reference=args.rights_reference,
                dataset_provenance={
                    "name": args.dataset_name,
                    "source_url": args.source_url,
                    "version": args.dataset_version,
                    "license_id": args.license_id,
                    "acquisition_date": args.acquisition_date,
                },
            )
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        print(
            f"Created {metadata['model_version']} with {metadata['training_image_count']} images."
        )
        print("This fixed-view research baseline is advisory only and is not factory-validated.")
    elif args.command == "dataset-validate":
        try:
            summary = validate_dataset(
                args.dataset_dir,
                rights_reference=args.rights_reference,
                manifest_path=args.manifest,
                dataset_name=args.dataset_name,
                source_url=args.source_url,
                dataset_version=args.dataset_version,
                license_id=args.license_id,
                acquisition_date=args.acquisition_date,
            )
        except (OSError, DatasetValidationError, ValueError) as exc:
            parser.error(str(exc))
        print(json.dumps(summary, indent=2))
    elif args.command == "evaluate-baseline":
        try:
            report = evaluate_folders(
                BaselineModel(args.model_path),
                args.normal_dir,
                args.anomaly_dir,
                product_code=args.product_code,
                asset_external_id=args.asset_id,
            )
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        report["rights_reference"] = args.rights_reference
        report["dataset_provenance"] = {
            "name": args.dataset_name,
            "source_url": args.source_url,
            "version": args.dataset_version,
            "license_id": args.license_id,
            "acquisition_date": args.acquisition_date,
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))
    elif args.command == "train-patch":
        input_dir = args.input_dir.resolve()
        if (
            not input_dir.is_dir()
            or input_dir.name.lower() not in {"normal", "good"}
            or input_dir.parent.name.lower() not in {"train", "training"}
        ):
            parser.error("Training input must be train/normal or train/good")
        train_paths = sorted(
            p
            for p in input_dir.iterdir()
            if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".bmp", ".webp"}
        )
        val_paths: list[Path] | None = None
        if args.val_normal_dir is not None:
            vdir = args.val_normal_dir.resolve()
            if (
                not vdir.is_dir()
                or vdir.name.lower() not in {"normal", "good"}
                or vdir.parent.name.lower() not in {"validation", "val"}
            ):
                parser.error("Validation input must be validation/normal or val/normal")
            val_paths = sorted(
                p
                for p in vdir.iterdir()
                if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".bmp", ".webp"}
            )
        try:
            metadata = train_patch_model(
                train_paths,
                args.model_path,
                product_code=args.product_code,
                asset_external_id=args.asset_id,
                source_description=args.source_description,
                rights_reference=args.rights_reference,
                validation_normal_paths=val_paths,
                target_fpr=args.target_fpr,
                dataset_provenance={
                    "name": args.dataset_name,
                    "source_url": args.source_url,
                    "version": args.dataset_version,
                    "license_id": args.license_id,
                    "acquisition_date": args.acquisition_date,
                },
            )
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        print(json.dumps(metadata, indent=2))
    elif args.command == "evaluate-manifest":
        try:
            report = evaluate_manifest(
                BaselineModel(args.model_path),
                args.manifest,
                args.dataset_dir,
                product_code=args.product_code,
                asset_external_id=args.asset_id,
                split=args.split,
            )
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))
    elif args.command == "benchmark-inference":
        sample_paths = sorted(
            p
            for p in args.sample_dir.iterdir()
            if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".bmp", ".webp"}
        )
        try:
            bench_report = benchmark_cpu_inference(
                BaselineModel(args.model_path),
                sample_paths,
                product_code=args.product_code,
                asset_external_id=args.asset_id,
                iterations=args.iterations,
            )
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        print(json.dumps(bench_report, indent=2))


if __name__ == "__main__":
    main()
