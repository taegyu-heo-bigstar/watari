# Watari — Entity Relationship Diagram

> [현행 기본 구성](OPTIONAL-SERVICES.ko.md) · Runtime DB의 service_settings는 단일 설정 행에 세대, 대상, 복원 여부와 마지막 결과를 저장한다. service_requests는 요청 ID를 기본키로 요청자, 요청 지문과 결과를 기록한다. 아래 고정 배치와 직접 승인 흐름은 기존 구성에 해당한다.

> [집행 권한 분리 모드](GOVERNANCE.ko.md)에서 제공하는 기능과 실행 절차를 확인한다. 아래 명세에는 목표 설계가 포함된다.

| 항목 | 값 |
|---|---|
| 문서 ID | WATARI-ERD-001 |
| 제품 버전 | 0.0.1 (MVP) |
| 문서 개정 | Rev. 3 + 단일 호스트 설계 보완 |
| 작성일 | 2026-12-15 |
| 상태 | 기존 목표 명세와 후속 설계. [현행 동작](IMPLEMENTATION.md) · [집행 분리](SINGLE-HOST.ko.md) |

## 1. 소유권

2~4절은 초기 논리 설계다. 현행 물리 스키마는 [Runtime](../runtime_controller/service.py), [Core](../core/service.py), [Light v3](light/DIAGRAMS.md), [Ryuzaki](../ryuzaki/outbox.py)에서 확인한다. DB 간 ID는 논리 참조다.

Core, Ryuzaki, Light, Kira Task Force이 서로 다른 SQLite 파일을 소유한다. Runtime은 운영 대상·연결·격리·집행 권위 데이터, Light는 사건·승인·정책, Core는 모델·분석·데이터 감사의 권위 데이터다. Rev. 1의 9개 테이블 단일 DB를 분리·확장한 논리/물리 초안(총 14개 목표 테이블). 타 DB의 식별자는 참조 문자열/스냅샷이며 DB 간 FK가 아니다.

## 2. Runtime DB (5개)

![2. Runtime DB (5개)](diagrams/images/Watari_ERD_v0.0.1/01.png)

[Mermaid source](diagrams/sources/Watari_ERD_v0.0.1/01.mmd)

| 테이블 | 추가 필드 / 제약 |
|---|---|
| instances | timestamps, 허용 서비스 유형/라벨, 정확한 ID 고정; 등록 해제 soft state |
| connections | desired/verified 참조 각각 nullable; last_good_config_ref, last_verified_at, version; 외부 영상은 Ringo FK 없음 |
| quarantines | opened_by/released_by 각각 UNIQUE, 승인 action ID snapshot, network scope, reason, 실제 상태 분리 |
| commands | action_id nullable UNIQUE(보안 명령별 고유), payload hash, actor, approved_scope snapshot, approved/expiry, registry_version, accepted/finished_at, failure_reason, observed_result |
| runtime_audit_logs | target_id/ID snapshot, requested_at, result_at, reason, immutable entry; 명령 거부는 command_id nullable |

열린 격리 하나: UNIQUE(target_id) WHERE released_at IS NULL. FK는 RESTRICT, 등록 해제나 ID 갱신으로 이력/격리를 우회하지 못한다. 동일 command_id는 동일 fingerprint만 멱등 반환.

## 3. Core DB (4개)

![3. Core DB (4개)](diagrams/images/Watari_ERD_v0.0.1/02.png)

[Mermaid source](diagrams/sources/Watari_ERD_v0.0.1/02.mmd)

models UNIQUE(model_id,version); 승인 경로/선택 해시, 파일 삭제 기능 없음. eyes_id/misa_id는 Runtime의 논리 ID snapshot; FK 아님. eyes_models는 관측된 모델 매핑이고 Runtime 제어의 권위가 아니다. analysis_events는 idempotent event_id, 기간/카메라 필터, source Docker ID snapshot. 동일 ID 상이한 본문 충돌. audit_logs에 삭제 범위/건수/요청자/결과/시각, 분석 이벤트 FK는 두지 않아 삭제 후 감사 보존. 분석 삭제와 감사 성공 행은 같은 트랜잭션.

## 4. Light DB (4개)

![4. Light DB (4개)](diagrams/images/Watari_ERD_v0.0.1/03.png)

[Mermaid source](diagrams/sources/Watari_ERD_v0.0.1/03.mmd)

threat_events: rule_id nullable, observation refs/times, confidence nullable, suggested_action, uncertainty, event fingerprint, received_at. source RYUZAKI_RULE/RYUZAKI_AGENT. incidents: status OPEN/REVIEW/RESPONDING/CONTAINED/RECOVERY_REVIEW/CLOSED, summary, affected services, recovery evidence. policies: 불변 버전, 관리자/생성 시각, 허용 조치·승인 조건. security_actions: target and Docker ID snapshot, exact scope including network IDs, approval/rejection timestamps, expiry, reason, command ID, response timestamps/observed result; 승인 후 범위 변경 금지, 변경은 신규 action/승인. 상태전이만 허용; 임의 수정·삭제 금지. command_id는 Runtime 원장과 논리 연결; FK 아님. Light 독립 DB에 승인·집행 결과를 보존하며 실제 실행 권위는 Runtime.

## 5. Ryuzaki DB (현행 2개 큐)

![Ryuzaki 영속 보고 큐](diagrams/images/Watari_ERD_v0.0.1/04.png)

[Mermaid source](diagrams/sources/Watari_ERD_v0.0.1/04.mmd)

pending_reports와 agent_pending_reports에 각 경로의 보고와 전송 상태를 보존한다. event_id는 각 큐의 기본 키다. DB는 Ryuzaki만 소유하며 Light 사건 DB와 직접 연결하지 않는다.

## 6. 무결성/장애

모든 DB는 SQLite FK를 연결별 활성화, schema version SQL migrations, UTC ISO 8601, 파라미터 바인딩, 유한 busy_timeout. 각 DB의 트랜잭션 원자성만 보장; API 전송·Docker 작업은 별도. Runtime 격리+명령 접수 원자 기록, Light는 action_id/command_id로 재조회. Core 중단 중에도 Light DB 및 Runtime DB만으로 승인·격리 집행 가능. Controller DB 오류/누락은 안전 정지(변경 거부); 복원 후 기존 격리와 ID·실제 상태를 대조. 백업은 DB별 일관 스냅샷, 교차 일관성 점검 필요. 보안/감사 기록 삭제 기능 금지. 비밀·원문 민감 로그·영상·모델 바이너리·추론 큐 저장 제외.

인덱스: connections 각 desired/verified FK, commands(target_id,accepted_at), quarantines(target_id,released_at), runtime_audit_logs(command_id), analysis_events(camera_id,occurred_at), threat_events(target_id,received_at), security_actions(incident_id,approval_status).

## 7. 요구사항 추적

DR-001/002/009→Runtime instances/connections/commands; DR-003→Core models/eyes_models; DR-004→Core audit_logs 및 Runtime runtime_audit_logs; DR-005→analysis_events; DR-006/008→Light threat_events/cases/policies; DR-007→Light security_actions 및 Runtime quarantines; DR-010→Ryuzaki pending_reports. AT-11/13/21~25에서 DB별 재시작·삭제·권한·일관성 확인. 원래 Rev.1 스키마와 호환 마이그레이션은 구현 데이터 존재 시 별도 검토(현재 문서 단계).

## 기술 근거

- Docker daemon 접근 보호: https://docs.docker.com/engine/security/protect-access/
- Docker 권한 제어: https://docs.docker.com/engine/extend/plugins_authorization/
- Docker SDK: https://docker-py.readthedocs.io/en/stable/containers.html
- Docker 네트워크: https://docs.docker.com/engine/network/
- SQLite FK: https://www.sqlite.org/foreignkeys.html
- NIST SP 800-61r3: https://csrc.nist.gov/pubs/sp/800/61/r3/final (탐지·대응·복구 책임 분리의 참고, 준수 인증 아님)
- OWASP Agentic AI: https://genai.owasp.org/ (에이전트 최소 권한 참고)


## Actual schema addendum

Runtime adds instance_versions, ringo_backend_refs, recovery_checks and connection_attempts; Core adds eyes_models; Ryuzaki has independent durable rule and agent pending reports and an in-memory rotation cursor; Light v3 adds policy_versions, death_note_policy, case_closures and decision_audit. These add to, not replace, existing data ownership and tables. See source migrations for actual schema; design diagrams remain the target model.

## 실행 권한과 변경 이력 · 목표 논리 ERD

![실행 권한과 변경 이력 · 목표 논리 ERD](diagrams/images/Watari_ERD_v0.0.1/05.png)

[Mermaid 원본](diagrams/sources/Watari_ERD_v0.0.1/05.mmd)

Runtime 소유의 계획 모델이다. principal과 new_epoch 조합은 유일하다. approval_ref와 assessment_ref는 각각 [Mikami](mikami/DIAGRAMS.md)와 [Matsuda](matsuda/DIAGRAMS.md)의 논리 참조다. ACTION_ROUTES에는 실제 접수된 경로만 한 건 기록한다.
