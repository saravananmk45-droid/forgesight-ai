# ADR-0002: Advisory Product with Human-Gated Industrial Safety Boundary

- **Status:** Accepted (Updated for Production v2.0 Real-Time Alerting & Zone Stop Announcements)
- **Original Date:** 2026-12-10 | **Updated Date:** 2026-12-15

## Context

ForgeSight AI monitors live industrial equipment streams and uploaded inspection media to detect pre-breakdown cracks, wear, thermal/spark anomalies, and assembly defects. Under **ISO 13849-1** and **IEC 61508**, non-deterministic AI/VLM systems must not act as Safety-Related Parts of Control Systems (SRP/CS) or autonomously trip uncertified physical PLC relays.

## Decision

1. **Zero Autonomous PLC Actuation:** ForgeSight AI never issues PLC hard-stop relay writes, machine-control parameter overrides, or mandatory-inspection waivers. Physical machine emergency stops remain strictly governed by authorized human operator SOP execution or independently certified ISO 13849-1 (PL d/e) / IEC 61508 (SIL 2/3) hardware safety interlocks.
2. **Sub-2-Second Advisory Alerting & Zone Containment Permitted:** Upon detecting a `CRITICAL_STOP` anomaly, ForgeSight AI is authorized—following site hazard assessment and commissioning—to:
   - Dispatch immediate incident emails to assigned `quality_engineer` and `maintenance_engineer` personnel; and
   - Push real-time WebSocket/MQTT alerts to the mapped `ZoneTerminal`, rendering a full-screen red containment overlay and speaking an automated TTS/PA voice stop instruction naming the exact `Zone_ID` and `Machine_ID`.
3. **Mandatory Human-in-the-Loop Closure:** Operators acknowledge alerts and confirm physical machine stops; Quality Engineers record final human dispositions and root-cause verification (`advisory_unconfirmed=true` for all AI hypotheses).
4. **Fail-Visible Degradation:** Camera loss, glare/blur degradation, Gemini API failures, or alert channel outages must surface explicit warnings and never suppress existing plant safety interlocks.
