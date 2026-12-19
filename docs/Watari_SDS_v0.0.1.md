# Watari — Software Design Specification

> [현행 기본 구성](OPTIONAL-SERVICES.ko.md) · Runtime의 Services가 변경을 직렬화하고 RoleDocker가 고정 명세와 설치 ID, 컨테이너 ID, 네트워크를 검증한다. 서비스 요청과 설정 세대는 Runtime DB에 저장한다. 아래 고정 배치와 직접 승인 흐름은 기존 구성에 해당한다.

> [집행 권한 분리 모드](GOVERNANCE.ko.md)에서 제공하는 기능과 실행 절차를 확인한다. 아래 명세에는 목표 설계가 포함된다.

| 항목 | 값 |
|---|---|
| 문서 ID | WATARI-SDS-001 |
| 제품 버전 | 0.0.1 (MVP) |
| 문서 개정 | Rev. 3 + 단일 호스트 설계 보완 |
| 작성일 | 2026-12-15 |
| 상태 | 기존 목표 명세와 후속 설계. [현행 동작](IMPLEMENTATION.md) · [집행 분리](SINGLE-HOST.ko.md) |

## 1. 구조와 책임


![1. 구조와 책임](diagrams/images/Watari_SDS_v0.0.1/01.png)

[Mermaid source](diagrams/sources/Watari_SDS_v0.0.1/01.mmd)

Kira Task Force는 Core 내부 라이브러리가 아닌 별도 프로세스·컨테이너·API·영속 볼륨이다. Watari repo 내 유지. Light는 자체 Incident/Policy/Approval/Response 모듈과 별도 최소 승인 UI/API를 가지며 Core의 브라우저 UI는 선택적 통합 뷰이다. Core 중단 시 승인 화면은 직접 Light 주소로 접근한다. Controller 및 Light는 Core 시작 의존성을 두지 않는다.

## 2. 모듈 및 클래스

| 설계 ID | 소유 서비스 / 모듈 | 책임 |
|---|---|---|
| DS-01 | Core InstanceService | 운영 요청 및 UI |
| DS-02 | Core StatusService | 제한 상태·통계·로그 |
| DS-03 | Core ConnectionService | 목표 설정 검증/요청 |
| DS-04 | Core ModelService | 모델 메타데이터 |
| DS-05 | Core Data/AuditService | 분석 이벤트, 데이터 감사, 통합 읽기 |
| DS-06 | Light IncidentService | 보고 검증/사건 통합 |
| DS-07 | Runtime AuthorizationPolicy | 서비스 토큰과 메서드/대상 권한 |
| DS-08 | Runtime RecoveryService | 원장 및 실제 Docker 상태 대조 |
| DS-09 | Runtime DockerAdapter | inspect/start/stop/restart/stats/logs/top/events, 제한 네트워크 disconnect |
| DS-10 | Runtime ConfigStore | 등록된 설정 파일만 원자 교체/복원 |
| DS-11 | 각 서비스 Repository | 독립 SQLite 트랜잭션/migration |
| DS-12 | Core Web / Light Approval Web | 일반 화면/독립 승인 화면 |
| DS-13 | Ryuzaki Agent | 제한 읽기 도구·가설·보고 |
| DS-14 | Light Policy/Approval/Response | 정책 버전·대상·승인·명령·검증·복구 |
| DS-15 | Misa/Eyes Contract | 공유 추론/헬스 |
| DS-16 | Ryuzaki RuleDetector | 관측·시간창 규칙·보고 |
| DS-17 | Runtime ConnectionController | 정상 연결 해제/재할당 |
| DS-18 | Core AnalysisDeletion | 분석 데이터 삭제+감사 |
| DS-19 | Runtime MutationGate/CommandLedger | 단일 변경 직렬화·지문·실행 이력 |
| DS-20 | Runtime QuarantineService | 권위 격리 및 보안 집행/해제 |
| DS-21 | Light RecoveryReview | 영향 확인·재검증·해제 승인 |

![2. 모듈 및 클래스](diagrams/images/Watari_SDS_v0.0.1/02.png)

[Mermaid source](diagrams/sources/Watari_SDS_v0.0.1/02.mmd)

## 3. API 계약 (논리 경로; 상세 스키마 별도)

| 서버 | 경로 / 메서드 | 허용 주체 |
|---|---|---|
| Core | GET/POST /instances; GET/DELETE /instances/{id}; POST /instances/{id}/{start,stop,restart} | 관리자; Runtime 호출 대행 |
| Core | GET/PUT/DELETE /connections/{misa_id} | 관리자 |
| Core | GET/POST /models; GET/POST /events/analysis; POST /events/analysis/delete | 관리자 또는 등록 Misa의 제한 제출 |
| Core | GET /audit | 관리자 |
| Ryuzaki | POST /monitor/poll; POST /investigate/{sid} | Ryuzaki 관리자 |
| Runtime | GET/POST /instances; GET/DELETE /instances/{id} | Core; 조회는 Light/Ryuzaki 제한 |
| Runtime | POST /instances/{id}/{start,stop,restart}; PUT/DELETE /connections/{misa_id} | Core만 |
| Runtime | GET /connections; GET /observations/{id}; GET /commands/{id}; GET /quarantines | 역할별 허용 대상/필드 |
| Runtime | POST /security/quarantine; POST /security/disconnect; POST /security/release | Light만; 승인 증표 필수 |
| Light | POST /reports | Ryuzaki Rule, Ryuzaki Agent |
| Light | GET /cases; GET /cases/{id}; GET/POST /policies | 관리자 |
| Light | POST /death-note/{id}/approve; POST /death-note/{id}/reject; POST /death-note/{id}/execute | 직접 인증된 관리자; 서버 정책 검사 |
| Light | GET /death-note/{id}; POST /cases/{id}/recovery-review | 관리자 |
| 각 서비스 | GET /health | 승인된 내부 주체 |

Eyes: POST /infer, GET /health,/metrics,/models. 구체 경로/스키마는 Ringo·Misa 소스 확인 후 확정. 모든 변경 API는 ID/대상/요청자 및 결과를 추적한다. Light UI는 별도 세션/CSRF 및 인증 비밀을 갖는다. Core UI는 Light 권한을 위조하지 않고 Light 독립 승인 페이지로 이동할 수 있다.

명령 예시 (논리 JSON): command_id, action_id, service_id, exact_docker_id, expected_registry_version, operation, approved_scope, approver_id, approved_at, expires_at, policy_version, request_fingerprint. 승인 시 영향 대상 및 네트워크 ID를 고정한다. Runtime은 인증된 Light의 승인 증표를 별도 검증(예: Light 서명, Runtime 공개키 및 서비스 인증; 키 형식 TBD)하고 허용 스키마/만료/대상/승인 범위/격리 상태 검사. 재전송은 동일 지문일 때만 기존 결과 반환. 승인 증표는 감사 가능하되 비밀 자체는 로그 금지. HTTP 403 권한, 409 충돌, 422 검증, 503 제어 불가; 접수와 실제 성공 구분.

## 4. 운영·보안 집행 알고리즘

- 단일 Controller worker와 전역 MutationGate로 등록/해제, 설정 변경, 시작/중지/재시작 및 격리를 직렬화한다. 보안 요청 우선 처리하되 이미 수행 중인 Docker 호출의 즉시 선점을 보장하지 않는다. 격리 영속 커밋 이후 일반 시작/재시작/연결 변경/재등록을 거부한다. 일반 중지 및 조회 정책은 허용 범위 내 유지한다.
- 운영 시작/재시작: 정확한 Docker ID 재확인→등록/격리/연결/의존성 검사→명령 원장 ACCEPTED 영속→Docker 호출→inspect 실제 확인→결과 저장. 실행 명령 성공과 앱 헬스는 분리한다. Eyes 중지/재시작은 목표·검증 연결 양쪽의 활성/미확인 소비자 검사.
- 연결 변경: 허용 설정 경로와 호환성 검증→백업→목표 PENDING→원자 파일 교체→해당 Misa 재시작→실제 연결 확인→APPLIED 또는 실패 및 제한 복원 시도. 연결 해제는 먼저 대상 Misa 중지 확인, 선택 필드 해제 후 설정 확인, DISCONNECTED; 미할당 시작 거부.
- Light 사건: 인증된 보고를 저장/중복 제거→사건 연결→정책 및 영향 검토→명시적 관리자 승인/반려→승인 범위에 묶인 요청을 Runtime에 직접 전송→명령 상태 조회 및 별도 실제 관측→결과 기록→복구 검토. Ryuzaki 규칙/Agent 보고는 명령이 아니며 직접 집행 불가.
- Runtime 격리: 인가/증표/대상/현재 버전 검증→열린 격리 및 명령 원장을 단일 트랜잭션으로 영속→중지→필요한 경우 승인된 전용 네트워크만 해제→inspect로 실제 상태 검증→SUCCEEDED/FAILED/UNKNOWN. 중지/차단 실패에도 격리 정책 유지. QUARANTINED+RUNNING은 실패 또는 미확인이다. 보안 대응은 활성 Eyes의 일반 중지 보호보다 우선하되 영향받는 Misa를 승인에 포함한다.
- 해제: Light의 원인 제거 검토 및 별도 승인→Runtime이 동일 격리 및 대상 검사→필요한 승인된 연결 복구 확인→격리 닫기. 자동 시작 없음. 일반 시작 시 별도 관리자 명령 및 필수 연결 확인. 네트워크 변경이 필요한 경우 미리 승인된 복구 범위만 적용, 실패 시 격리 유지.
- 장애: Docker 호출과 DB 트랜잭션은 하나의 원자 작업이 아니다. 응답 유실/재시작 후 원장의 미완료 상태를 inspect로 대조하고 확인 불가 시 UNKNOWN; 무조건 재실행 금지. 권위 DB 오류/복구 미완료 시 변경 명령 fail-closed. Light는 동일 command_id로 상태 조회/제한 재시도하고 Core 장애와 Controller 장애를 구분한다.

## 5. 데이터/관측 설계

runtime.db: 등록, 연결, 격리, 명령 원장, 실행 감사. watari.db: 모델, Eyes 모델 메타데이터, 분석 이벤트, 데이터 감사. light.db: 위협, 사건, 정책, 보안 조치. ryuzaki.db: 규칙 탐지 보고의 영속 전송 큐. ERD 참조. DB 간 직접 쓰기·분산 FK 금지, UUID/정확한 Docker ID·version 스냅샷으로 참조하고 재검증한다. 각 DB 단일 소유, FK ON, 유한 busy_timeout, 번호 SQL migration, 파라미터 바인딩. DB별 백업과 복원 후 참조/격리/실제 상태 대조. 분석 삭제는 Core에서 승인 범위/건수 검증 및 단일 DB 트랜잭션으로 기록; 감사/격리/사건·모델 파일 보존.

RuleMonitor는 제한된 Runtime inspect/stats/top/events/logs를 사용, 규칙 버전/시간창/증거를 Light에 전달. Docker events 누락 시 재조회, 이상/정상/미확인 구별. Ryuzaki는 Kira Task Force의 허용 읽기 도구를 선택하며 입력/출력은 비신뢰, 임의 셸과 URL 요청 금지, 도구/시간/데이터 크기 예산, 비밀 마스킹, 외부 전송 기본 비활성. 모델·Agent 프레임워크 TBD. Light는 자체 조회로 결과를 확인하고 모델 confidence만으로 집행하지 않는다.

## 6. 기술 및 배포 구조

Python, FastAPI, Pydantic, HTTPX, sqlite3, Docker SDK(Controller만), Jinja2/HTML/CSS/JS, YAML, uv, pytest, Docker Compose 권장. 라이브러리 버전 TBD.

```text
watari/
  core/src/watari_core/
  ryuzaki/src/watari_ryuzaki/
  light/src/watari_light/
  runtime_controller/src/watari_runtime/
  contracts/
  migrations/{core,light,runtime}/
  deployment/
  tests/{unit,integration,security}/
  docs/
  compose.yaml
  pyproject.toml
  uv.lock
```

컨테이너별 Dockerfile, 개별 SQLite volume, 별도 자격증명. Controller만 Socket 및 승인된 Misa 설정 디렉터리 마운트; 모델 파일은 Eyes RO. 관리 내부망, 브라우저는 Core 및 Light 승인 UI에만 제한된 사설망 접근. Runtime API 외부 공개 금지. Core→Runtime, Ryuzaki→Runtime 읽기, Light→Runtime은 서로 다른 인증 주체. Runtime 및 Light의 시작/헬스는 Core에 의존하지 않으며 전체 Compose 중단/호스트 장애는 별도. `privileged: true` 및 Docker Socket 단순 RO를 권한 분리로 간주하지 않는다. 관리 대상 restart 정책은 초기 no 권장. CPU/RAM/GPU는 정적 설정.

## 7. 구현·검증 순서 및 ADR

P0: 연동 확인→Controller 인증/원장/등록/제어→Core UI/모델/연결→AT-01~07,11,12,15~17. P1: 규칙·Agent→Light 사건/승인→Controller 격리/해제/차단→분석 삭제/백업→AT-08~10,13~14,18~26. 전체 회귀 필요.

ADR-01 단일 호스트, ADR-02 정적 자원, ADR-03 수동 할당, ADR-04 네 DB의 독립 소유(신규), ADR-05 Runtime 전역 직렬화(이전 Core에서 이동), ADR-06 독립 Light 승인 UI(신규), ADR-07 허용된 컨테이너/네트워크 범위, ADR-08 Socket Controller 단독(변경), ADR-09 AI 읽기 전용, ADR-10 Core 장애 독립 집행. Controller 단일 장애·고권한, DB 간 일관성, 외부 CLI 우회 위험 수용. 구현 전 실제 Ringo/Misa 설정/프로토콜 및 인증/네트워크 복구 계약 검증 필요.

## 기술 근거

- Docker daemon 접근 보호: https://docs.docker.com/engine/security/protect-access/
- Docker 권한 제어: https://docs.docker.com/engine/extend/plugins_authorization/
- Docker SDK: https://docker-py.readthedocs.io/en/stable/containers.html
- Docker 네트워크: https://docs.docker.com/engine/network/
- SQLite FK: https://www.sqlite.org/foreignkeys.html
- NIST SP 800-61r3: https://csrc.nist.gov/pubs/sp/800/61/r3/final (탐지·대응·복구 책임 분리의 참고, 준수 인증 아님)
- OWASP Agentic AI: https://genai.owasp.org/ (에이전트 최소 권한 참고)


## Implementation addendum

Runtime reads exact image metadata and health telemetry; version registry and warning-only compatibility checks are isolated from control. Recovery does not replay commands. Light stores immutable policy snapshots and close records; Ryuzaki uses bounded rotation and durable outbox. See [operations and acceptance](OPERATIONS-AND-ACCEPTANCE.md).

## 집행 경로 분리 설계 · 계획

사건마다 여러 대응 조치가 있을 수 있다. 조치별 배정은 하나다. 기존 Light의 사건 저장 기능은 확인집행 경로에서도 독립적으로 읽을 수 있게 분리한다. 자율 권한 정지로 사건 조회와 관리자 승인이 함께 차단되지 않도록 한다.

- 사건 배정 시 action_id와 대상 범위의 스냅샷을 고정한다. 경로를 바꾸기 전에 기존 명령 접수 여부를 확인한다. 두 경로가 경합하면 Runtime이 동일 action_id의 중복 집행을 거부한다.
- Light 자율 요청은 허용 정책과 권한 세대를, Mikami 요청은 건별 결정과 승인 기한을 검사한다. 지정된 경로의 검증 실패를 다른 경로의 허가로 해석하지 않는다.
- Matsuda의 결정과 Runtime이 실제로 반영한 상태를 분리한다. 제한이 적용된 뒤에도 등록 대상의 기존 격리는 그대로 유지한다. 복권은 새 세대로만 허용한다.
- 배포 순서는 기록 전용 대조, 모의 권한 전환, 관리자 확인 경로 이관, 제한된 자율 범위 검증이다. 이전 경로로 돌아갈 때 중복 승인을 막고 과거 명령은 조회만 한다.

[클래스](Watari_Class_Diagram_v0.0.1.md) · [Mikami 설계](mikami/SDS.md) · [Matsuda 설계](matsuda/SDS.md)
