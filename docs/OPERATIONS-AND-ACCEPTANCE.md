# Operational improvements and acceptance record (development, 0.0.1)

Baseline: Ringo 5a1f046d18edd902d5a95c4fabbbbacc67b9a9d3; Misa bc11a5bb951a6a21f45aafe9e47d483055604055; Watari 3e4c5545df775c7736de881fdf2bce7f5f23d395. No production DB, host, release, or main branch changed. Local test results for this implementation: Watari 30 passed, 1 explicitly opt-in real Docker test skipped; Ringo 23 Python tests passed; Misa 20 Python tests passed. Not a full AT/UIT acceptance certification.

| Work | Implementation / evidence | Outstanding gate |
|---|---|---|
| WAT-V01–05 | VERSION, version schema, version APIs, version registry tests, image adapter, warning matrix | actual image/contract combinations, independent app query compared to actual image |
| WAT-01 | dependency verification, rollback result and observation, Runtime audit and recovery tests | physical connection/rollback and restart races |
| WAT-02 | bounded local Eyes Docker healthcheck telemetry, Core Eyes observation | two real consumers, queue saturation, real weights/model identity |
| WAT-03 | disposable smoke infrastructure and managed-media procedure below | actual camera, two Misas, shared/reassigned Eyes, throughput and independent execution |
| WAT-04 | readiness and interrupted command reconciliation, no automatic replay | actual Docker/DB/network downtime, active quarantine recovery |
| WAT-05 | rule health/restart/resource thresholds, round-robin, durable report queues and retry limits | structured auth/log/event sources, private LLM and fault-injection acceptance |
| WAT-06 | Light schema v3 policy revisions, action snapshot/expiry, close/review, named admin sessions | multi-admin deployment, complete adversarial/expiry and migration acceptance |
| WAT-07 | SQLite individual backup/offline restore-test and cross-reference review | consistent four-volume restore rehearsal, real Docker identity comparison and deployment approval |
| WAT-08 | Core and Light server-rendered admin pages with CSRF and independent sessions | full Rev.3 UX and browser UIT acceptance; not a production identity provider |
| WAT-09 | current implementation notes, SRS/ERD/UI addenda | full FS/SDS/diagrams/Library reconciliation and AT-01–26 review |

## Runtime recovery
Health remains liveness; readiness checks own database/dependencies. Interrupted commands are UNKNOWN, not retried. Review observations and audit, then call POST /instances/{sid}/reconcile via Core using its administrator token. This reads the actual registered Docker identity/state and records a recovery review; it does not replay prior actions or automatically release quarantines. Continue normal operation only after review. Managed targets and management containers retain restart:no; changing policies requires separate deployment review.

## Web access
Core: http://127.0.0.1:8100/ui ; Light: http://127.0.0.1:8101/ui . Independent login, CSRF-protected mutation forms and HttpOnly session cookies. Optional WATARI_CORE_WEB_ADMINS and WATARI_LIGHT_WEB_ADMINS are JSON mappings of username to separate strong password; keep them out of source and logs. When configured, use the named account for individual attribution; legacy administrator bearer API remains supported. Enable WATARI_UI_SECURE_COOKIE=true only behind trusted HTTPS; never publish the raw management ports. Sessions are process-local and lost on restart. The UI is an MVP operational console; it does not render every final UI specification screen.

## Backup and isolated restore
Before upgrade, quiesce all management writes at an approved maintenance window; make four separate SQLite backups and copy managed configurations and securely protected deployment settings. Use offline copies/host volume access in an isolated location; never mount the Docker socket in extra services. From an installed Watari environment:
```sh
python -m watari_common.backup backup /private/source.db /private/backups/source.db
python -m watari_common.backup verify /private/backups/source.db
python -m watari_common.backup restore-test /private/backups/source.db /private/rehearsal/source.db
python -m watari_common.backup verify-set /private/rehearsal/runtime.db /private/rehearsal/core.db /private/rehearsal/light.db /private/rehearsal/ryuzaki.db
```
Never overwrite original databases; the script refuses existing destinations. Snapshot integrity, FK checks and cross-reference checks do not constitute a live restore or atomic four-service snapshot. Compare row counts, exact registration IDs, open quarantines, commands and pending reports. If any discrepancy remains, do not activate the restored Runtime; reconcile against actual Docker state before changing targets. Protect all copies with private permissions and an operator-approved retention policy. Do not delete the originals or security audit.

## Disposable managed-media acceptance (not executed)
Use a dedicated host/Compose projects, backed-up empty test DBs and private media network; never use real production targets. Follow the Ringo and Misa managed integration documents. Build with recorded clean Git SHA, record docker inspect Image IDs, declared product/contract versions and model artifact hash. Connect two independently configured Misa services to one warmed Eyes, each with distinct ID/output and video source; confirm both show APPLIED configuration with fresh processed-frame health fingerprints, and Eyes reports model/queue metrics and both consumers. Record actual frames, throughput, latency p50/p95, CPU/GPU, RAM and queue saturation (do not invent thresholds).

Repeat after adding a second Eyes and explicitly reassigning one Misa. Disconnect/unavailable Eyes and invalid stream, confirm rollback versus failure and no false healthy status. With test streams flowing, stop only watari-core; verify new processed-frame health observations from both Misa containers, then use Light directly for an approval-controlled disposable target test. Restore Core in finally. Run each service independently, then test Runtime/Light/Ryuzaki restart, delayed/missing Docker/DB replies, quarantine persistence, and review unknown commands (never replay them automatically). Record raw timestamped evidence with secret redaction. Do not populate the compatibility matrix until tested image and revision tuples are known.
