# Watari v0.0.1 — implementation preview

[LLM providers and scheduled reviews](LLM-AND-REVIEWS.ko.md) · Public KEV retrieval defaults to enabled while Ryuzaki runs. Set `RYUZAKI_SCHEDULED_REVIEWS=0` to disable scheduled requests. Model use is opt-in.

[Installation and migration](OPTIONAL-SERVICES.ko.md) · Only Core and Runtime start by default. Use /ui/services to enable monitoring, analysis, confirmation through Mikami and supervision through Matsuda. Direct Light approval applies only to [legacy four-service installations](GOVERNANCE.ko.md).

This is an initial implementation, not production-ready or full Rev.3 conformance.

Implemented: independent FastAPI Core, Light, Ryuzaki, Runtime services; SQLite per service (including Ryuzaki rule outbox); role-token authorization; registered exact container identity with management labels; normal lifecycle; explicit approved Light quarantine/stop/release and limited labeled Docker network disconnect; command fingerprint and audit; basic model registry and analysis metadata deletion; Ryuzaki's independent periodic fixed status rules with persistent report queue; bounded read-only Ryuzaki heuristic plus opt-in local-model planner; opt-in JSON connection configuration and health fingerprint contract. Only Runtime mounts Docker socket.

Limitations: Ryuzaki defaults to a heuristic planner. Ryuzaki and Light independently support OpenAI, Gemini and local Ollama. Structured model outputs are validated and live model calls remain untested. Fine-grained process detection/host PID actions, comprehensive authentication/log/event rules, live four-database restore, final browser UX and full AT-01~26 acceptance not implemented or unverified. Configuration changes require a compatible application, a directory mount and observed health fingerprint. Existing Ringo/Misa require managed integration; never treat registration alone as application-level compatibility. Docker access is high privilege; Docker root/CLI outside Watari bypasses enforcement. Restart policy must be no on managed targets. Secrets must be unique; use only private management network and loopback-published API. Do not use with untrusted containers. No arbitrary shell, network-wide scan, or autonomous security actions. Release does not start the target.

## Run
```sh
cp .env.example .env
# Fill RUNTIME_CORE_TOKEN, CORE_ADMIN_TOKEN and MISA_INGEST_TOKEN with unique random values >=32 chars.
mkdir -p managed-configs models
docker compose up -d --build
```
Core: localhost:8100/docs; Light: localhost:8101/docs; Ryuzaki: localhost:8102/docs. For API calls use Authorization: Bearer <role-specific token>. Runtime is not published. Use HTTP only on trusted local/private paths; TLS/access proxy not included. Operator prepares explicitly labeled targets: watari.managed=true, watari.service_id=<logical-id>, watari.service_type=ringo|misa|eyes, restart: "no". Register using full Docker ID. Controller rejects unknown and mismatched identities.

## Tests
```sh
pip install -e '.[test]'
pytest -q
# Only on disposable Docker environment:
docker pull alpine:3.20
WATARI_REAL_DOCKER_TEST=1 pytest -q tests/test_docker_integration.py
```
CI runs simulated API integration, disposable Docker lifecycle, and four-service Compose smoke test. See GitHub Actions for actual results; no claim of complete acceptance-test conformance.

## Cross-project integration

- Misa managed mode: https://github.com/taegyu-heo-bigstar/misa/blob/dev/docs/WATARI-INTEGRATION.md
- Ringo private RTSP mode: https://github.com/taegyu-heo-bigstar/ringo/blob/dev/docs/WATARI-INTEGRATION.md

These are opt-in previews. Existing standalone modes unchanged. For an actual end-to-end run, prepare the shared private network and warm Eyes with model weights, then create the managed Misa and register full Docker IDs. Ringo registration currently manages its gateway only, not the full Compose group. Live video, multi-client model performance and full acceptance tests remain unverified. Local-model planner requires explicitly provisioned private Ollama-compatible server reachable from Ryuzaki; no external model endpoint is enabled by default.

## Rev. 3

Watari Core and Kira Task Force remain separate Compose services (`watari-core`, `kira-task-force`). Ryuzaki owns both threat-detection paths. `POST /monitor/poll` is moved from Core (8100) to Ryuzaki (8102). The new `LIGHT_RYUZAKI_RULE_TOKEN` replaces the obsolete `LIGHT_CORE_TOKEN`; existing agent report token `LIGHT_RYUZAKI_TOKEN` is retained. Read [upgrade notes](OPERATIONS-AND-ACCEPTANCE.md) before upgrading. Rule detection now also checks unhealthy state, restart drift and opt-in CPU/memory thresholds; structured authentication/log/event ingestion remains future work.

Light DB 스키마 v3 (v2 기록 보존): cases/reports/death_note, 기본 사인 heart_attack, 기존 데이터 원자적 마이그레이션 및 API 호환 별칭. [상세 기록 정책](light/DEATH_NOTE.md).


## Version and operational update

See [VERSIONING](VERSIONING.md) and [operations and acceptance status](OPERATIONS-AND-ACCEPTANCE.md) for implementation scope, named admin sessions, version/compatibility observations, Light policy snapshots, Eyes metrics, interrupted-command review, backup rehearsal and remaining gates. Core and Light have separate MVP web consoles at /ui; existing API docs remain available.
