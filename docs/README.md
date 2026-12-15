# ForgeSight AI Documentation Index

| Field | Value |
|---|---|
| **Baseline Version** | 2.0 (100% Local End-to-End Requirement Baseline; Baseline v1.0 Explicit) |
| **Scope Policy** | 100% Local End-to-End Execution — Cloud Deployment Out of Scope |
| **Date** | 2026-12-15 |
| **Keycloak Realm** | `forgesight-prod` (7 Canonical Roles) |
| **PDF Build Tool** | `scripts/render_docs.py` (outputs to `docs/pdf/`) |

---

## 1. Canonical Engineering Specifications (Markdown & Compiled PDFs)

| # | Document ID | Title | Markdown Source | Compiled PDF |
|---|---|---|---|---|
| 1 | `FS-DOC-01` | Complete Business Requirements Document (BRD) | [01_Business_Requirements_Document.md](01_Business_Requirements_Document.md) | [ForgeSight_01_Business_Requirements_Document.pdf](pdf/ForgeSight_01_Business_Requirements_Document.pdf) |
| 2 | `FS-DOC-02` | User Stories and Acceptance Criteria | [02_User_Stories_and_Acceptance_Criteria.md](02_User_Stories_and_Acceptance_Criteria.md) | [ForgeSight_02_User_Stories_and_Acceptance_Criteria.pdf](pdf/ForgeSight_02_User_Stories_and_Acceptance_Criteria.pdf) |
| 3 | `FS-DOC-03` | Frontend Development and Technical Specification | [03_Frontend_Development_Specification.md](03_Frontend_Development_Specification.md) | [ForgeSight_03_Frontend_Development_Specification.pdf](pdf/ForgeSight_03_Frontend_Development_Specification.pdf) |
| 4 | `FS-DOC-04` | Backend Development and Technical Specification | [04_Backend_Development_Specification.md](04_Backend_Development_Specification.md) | [ForgeSight_04_Backend_Development_Specification.pdf](pdf/ForgeSight_04_Backend_Development_Specification.pdf) |
| 5 | `FS-DOC-05` | Overall Technology Stack & Local End-to-End Architecture | [05_Overall_Technology_Stack.md](05_Overall_Technology_Stack.md) | [ForgeSight_05_Overall_Technology_Stack.pdf](pdf/ForgeSight_05_Overall_Technology_Stack.pdf) |

---

## 2. Setup Guide & Architecture Decision Records (ADRs)

- **Local Setup Guide:** [Environment_Setup_Guide.md](Environment_Setup_Guide.md)
- **ADRs:**
  - [ADR-0001: Initial Technology Stack (M1 Historical; Superseded by FS-DOC-05)](adr/ADR-0001-initial-technology-stack.md)
  - [ADR-0002: Advisory Product with Human-Gated Safety Boundary](adr/ADR-0002-advisory-read-only-industrial-boundary.md)
  - [ADR-0003: Provenance, Evidence Integrity, and Dataset License Gate](adr/ADR-0003-provenance-and-license-gate.md)
  - [ADR-0004: Dual Multimodal Ingestion, Google Gemini API & 7-Role Keycloak RBAC](adr/ADR-0004-dual-multimodal-gemini-and-7-role-keycloak-rbac.md)
