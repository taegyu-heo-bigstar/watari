# Light — Death Note 기록 정책 (DB schema v3)

제품 버전 0.0.1, Rev. 3. 대상은 관리가 허용된 Docker 컨테이너뿐이다. 사인은 원작을 반영한 상징적 메타데이터이며 실제 운영 명령과 무관하다.

## 실제 ERD

![Light ERD](../diagrams/images/light/DIAGRAMS/08.png)

[Mermaid source](../diagrams/sources/light/DIAGRAMS/08.mmd)

- cases: 사건과 대상 ID/Docker ID.
- reports: Ryuzaki 보고, 사건 FK, 출처 및 원본 지문.
- death_note: 18개 컬럼. 사건 FK, 명령 ID UNIQUE, 기록/승인 주체, 대상 스냅샷, operation, reason, cause_of_death, scope, approval, claim, result 및 시간.

## 기록 의미

| 필드 | 의미 |
|---|---|
| written_by | 인증된 작성 역할 light-admin (개인 계정 식별 아님) |
| approved_by | 명시 승인 시 light-admin |
| victim_id / victim_docker_id | 등록된 대상 서비스 및 정확한 Docker ID |
| operation | 실제 제어 계약: quarantine/disconnect/release |
| reason | 판단 사유, 미입력은 복구 사유 또는 not_specified |
| cause_of_death | 기본 heart_attack; 다른 상징적 값 지정 가능, release는 NULL |
| written_at / approved_at | 제안 / 승인 시각 |
| executed_at | Runtime 원장의 명령 접수 시각; 성공 보장은 아님 |
| death_at | Kira Task Force가 새 종료 전이를 확인한 시각; Docker 내부 실제 종료 시각과 구별 |

현재 quarantine과 disconnect는 모두 컨테이너 중지를 수반하는 명령이다. 이미 중지된 대상의 격리에는 새 death_at을 기록하지 않는다. release는 cause_of_death와 death_at 모두 NULL. 실패 또는 미확인 결과에는 종료를 추정하지 않는다. 재실행은 기존 명령 ID와 원장의 결과를 사용한다. 사인, 작성자, 사유는 실제 서명 증표에 포함되는 제어 범위를 변경하지 않는다.

## v2 이관 이력과 v3 적용

배포 전에 Light 서비스를 중지하고 light.db 및 관련 WAL/SHM(또는 SQLite의 backup API를 사용한 일관된 백업)을 보존한다. 새 Light 시작 시 [storage.py](../../light/storage.py)가 BEGIN IMMEDIATE 트랜잭션으로 incidents/threats/actions를 cases/reports/death_note로 복사한다. ID, 관계, 원본 JSON, 기존 서명, 승인 및 결과, 원래 생성 시각을 유지한다. 구버전 기록에서 알 수 없는 작성 주체, 사인, 실행/종료 시각은 NULL. 승인 증표에서 확인 가능한 승인자는 이관한다. 행 수 및 FK 검사 후 기존 테이블 삭제, 이전 v2의 user_version은 2였다. 현재 초기화는 추가 테이블과 기본 정책을 생성하고 user_version=3으로 완료한다. 실패 시 롤백; 부분/혼합 스키마는 거부한다. 이미 이전한 DB에서는 재실행해도 중복되지 않는다. 롤백 배포 시 백업 DB 복원 필요; 구버전 앱은 v2 DB를 직접 사용할 수 없다.

## API

[API 명세](API.md). 새 기본 경로 /reports, /cases, /cases/{iid}/death-note, /death-note/{aid}. 구 경로는 호환 별칭. 기존 Ryuzaki report payload의 event_id와 Kira Task Force의 action_id 서명 계약 유지. 자동 집행 없음: 승인과 실행은 별도 관리자 요청이다.

## 검증

[마이그레이션 시험](../../tests/test_light_storage.py), [통합 시험](../../tests/test_integration.py), [실제 Docker Compose smoke](../../tests/compose_smoke.py).


## Schema v3 addendum

Existing v2 entries and cause_of_death remain unchanged. Additive tables store policy revisions, action policy snapshots, explicit case closures and administrator decision audit. New approval and execution validate policy and expiry; earlier recorded outcomes remain accessible. See [operations](../OPERATIONS-AND-ACCEPTANCE.md).
