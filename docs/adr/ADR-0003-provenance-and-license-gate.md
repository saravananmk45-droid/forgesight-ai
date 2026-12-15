# ADR-0003: Provenance, Evidence Integrity, and Dataset License Gate

- **Status:** Accepted (Aligned with Production v2.0 Evidence Vault)
- **Original Date:** 2026-12-10 | **Updated Date:** 2026-12-15

## Decision

1. **Cryptographic Evidence Provenance:** Every captured camera frame, video clip, annotated overlay, `GeminiAnalysis` JSON payload, and correlated `ProcessMeasurement` snapshot records its `SHA-256` digest, model/prompt/schema versions, and append-only `AuditEvent` hash-chain link.
2. **Dataset License & Leakage Gate:** Every training/evaluation `DatasetVersion` must record source URL, license, acquisition date, rights clearance (`--rights-reviewed`), split membership, and `SHA-256` / perceptual `dhash` cross-split duplicate verification. Unknown or non-commercial licenses block production model training.
3. **Segregation of Duties (SoD):** `ml_engineer` users cannot approve their own `ModelVersion` promotions; `quality_engineer` approval is required via dual-party `ApprovalRequest`.
