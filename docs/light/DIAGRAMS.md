# Light — 기능 및 구조 다이어그램

| 항목 | 값 |
|---|---|
| 문서 ID | LGT-DIA-001 |
| 제품 버전 | v0.0.1 Development Preview |
| 작성일 | 2026-12-15 |
| 기준 | AS-IS 구현, [6db4289](https://github.com/taegyu-heo-bigstar/watari/commit/6db42894153536edc6ad7ce79f0934653716fb35) |
| 관련 문서 | [구현 현황](README.md) · [API](API.md) · [Ryuzaki 다이어그램](../ryuzaki/DIAGRAMS.md) |

기능 분해 및 컴포넌트는 논리적 책임을 나타내며 현재 코드는 service.py의 create_app 내부 라우트 함수로 구현되어 있다. 별도의 PolicyEngine, IncidentManager 등의 클래스가 존재한다고 간주하지 않는다.

## LGT-D01. 시스템 컨텍스트 / 권한 경계

```mermaid
flowchart LR
    A["관리자"] -->|"제안·승인·집행"| L
    subgraph W["Watari 배포 환경"]
        C["Watari Core"]
        R["Ryuzaki"]
        L["Light"]
        T["Runtime Controller"]
        C -->|"정적 위협 보고"| L
        R -->|"동적 위협 보고"| L
        C -->|"일반 운영 제어"| T
        L -->|"승인된 보안 집행 요청"| T
        R -->|"읽기 전용 관측"| T
    end
    T -->|"Docker Socket"| D["Docker Engine"]
    D --- S["등록된 관리 대상"]
```

Light는 Core의 일반 운영 권한을 사용하지 않으며, 자체 인증 경로에서 승인된 보안 명령을 Runtime으로 전달한다. Runtime만 물리적 Docker 제어 권한을 갖는다.

## LGT-D02. 기능 분해도 (FBD)

```mermaid
flowchart TD
    L["Light"]
    L --> F1["F1 위협 접수"]
    L --> F2["F2 사건 관리"]
    L --> F3["F3 대응 조치 제안"]
    L --> F4["F4 승인 관리"]
    L --> F5["F5 보안 집행"]
    L --> F6["F6 이력 및 복구"]
    F1 --> F11["출처 토큰·스키마 검증"]
    F1 --> F12["등록 ID·Docker ID 검증"]
    F1 --> F13["중복/지문 검사·마스킹"]
    F2 --> F21["신규 사건 생성"]
    F2 --> F22["기존 미종결 사건 통합"]
    F2 --> F23["사건·보고 조회"]
    F3 --> F31["관리자 조치 제안"]
    F3 --> F32["대상·의존성·네트워크 범위"]
    F4 --> F41["명시 승인"]
    F4 --> F42["반려"]
    F4 --> F43["HMAC 증표 / 300초 만료"]
    F5 --> F51["격리 및 중지"]
    F5 --> F52["격리 후 네트워크 해제"]
    F5 --> F53["격리 해제 요청"]
    F6 --> F61["결과 조회 및 기록"]
    F6 --> F62["성공 시 사건 상태 갱신"]
    F6 --> F63["해제 제안 시 복구 사유"]
```

| 기능 | 실제 소스 근거 |
|---|---|
| F1–F2 | report, incidents, incident |
| F3 | propose |
| F4 | approve, reject |
| F5–F6 | execute, get_action, Runtime.security |

자동 위협 수준별 정책, 정책 CRUD, 자동 복구 판정 및 사건 종결은 아직 구현되지 않았다.

## LGT-D03. 컴포넌트 및 배포 구조

```mermaid
flowchart TB
    ADM["관리자 HTTP client"] -->|"loopback 8101 → 8000"| API
    subgraph LT["light 컨테이너"]
        MAIN["main.py<br/>앱 초기화 및 환경변수"]
        API["FastAPI create_app"]
        MAIN --> API
        IN["보고·사건 라우트"]
        PROP["조치 제안 라우트"]
        APPROVE["승인·반려 라우트"]
        EXEC["집행·조회 라우트"]
        DB["공통 DB wrapper"]
        SIGN["공통 HMAC sign"]
        CLI["Runtime HTTP Client"]
        API --> IN
        API --> PROP
        API --> APPROVE
        API --> EXEC
        IN --> DB
        PROP --> DB
        APPROVE --> DB
        EXEC --> DB
        APPROVE --> SIGN
        IN --> CLI
        PROP --> CLI
        EXEC --> CLI
    end
    DB --> V[("light-db volume<br/>/data/light.db")]
    CLI -->|"management 네트워크"| RT["runtime:8000"]
    RT --> RD[("runtime.db")]
    RT --> DOCKER["Docker Engine"]
```

라우트 그룹은 논리적 구분이며 물리적으로 별도 서비스/클래스가 아니다. 관리자 인증은 토큰 기반이고 별도의 로그인/세션 웹 UI는 아직 없다.

## LGT-D04. 클래스 및 코드 의존 관계

```mermaid
classDiagram
    direction LR
    class Report {
        +event_id
        +target_id
        +docker_id
        +severity
        +evidence
        +uncertainty
    }
    class Proposal {
        +operation
        +networks
        +recovery_reason
    }
    class BaseModel
    class FastAPI
    class DB {
        +path
        +tx()
        +one(sql, args)
        +all(sql, args)
    }
    class Client {
        +url
        +token
        +call(method, path, body)
    }
    BaseModel <|-- Report
    BaseModel <|-- Proposal
    FastAPI ..> Report : request validation
    FastAPI ..> Proposal : request validation
    FastAPI ..> DB : route closures
    FastAPI ..> Client : runtime calls
```

Report와 Proposal은 Pydantic 모델이며, 보고/조치 핸들러는 create_app 내부 함수다. DB와 Client는 watari_common에서 제공한다.

## LGT-D05. 위협 접수 및 사건 통합 — 활동 다이어그램

```mermaid
flowchart TD
    S["POST /threats"] --> AUTH{"출처 인증 및 스키마 유효?"}
    AUTH -->|아니오| ERR["HTTP 오류"]
    AUTH -->|예| V["event_id / target_id 검증<br/>원본 지문 생성"]
    V --> RT["Runtime 등록 대상 조회"]
    RT --> ID{"Docker ID 일치?"}
    ID -->|아니오| E409["409"]
    ID -->|예| RED["증거·불확실성 마스킹"]
    RED --> OLD{"event_id 존재?"}
    OLD -->|예| HASH{"지문 일치?"}
    HASH -->|아니오| E409
    HASH -->|예| RESP["기존 incident_id 반환"]
    OLD -->|아니오| CASE{"동일 대상·Docker ID의<br/>미종결 사건 존재?"}
    CASE -->|예| LINK["기존 사건 선택"]
    CASE -->|아니오| NEW["OPEN 사건 생성"]
    LINK --> WRITE["보고 레코드 저장"]
    NEW --> WRITE
    WRITE --> RET["incident_id 반환"]
```

원본 지문은 출처와 보고 본문을 기준으로 생성한다. 실제 등록 정보는 Runtime에서 확인하며, 보고만으로는 자동 대응하지 않는다. 사건 및 보고 쓰기는 Light DB 트랜잭션 내에서 수행한다.

## LGT-D06. 보안 집행 — 시퀀스 다이어그램

```mermaid
sequenceDiagram
    actor A as 관리자
    participant S as Core 또는 Ryuzaki
    participant L as Light
    participant LB as light.db
    participant R as Runtime
    participant RB as runtime.db
    participant D as Docker Engine
    S->>L: POST /threats
    L->>R: 대상 ID 조회
    R-->>L: 등록 및 현재 정보
    L->>LB: 사건 / 보고 기록
    L-->>S: incident_id
    A->>L: POST /incidents/{iid}/actions
    L->>R: 대상 / 연결 조회
    R-->>L: 영향 범위 자료
    L->>LB: action PENDING 저장
    L-->>A: action_id 및 scope
    alt 반려
        A->>L: POST /actions/{aid}/reject
        L->>LB: REJECTED 저장
    else 명시 승인
        A->>L: POST /actions/{aid}/approve
        L->>L: HMAC 서명 및 300초 만료
        L->>LB: APPROVED 및 claim 저장
        A->>L: 별도 POST /actions/{aid}/execute
        L->>R: 승인 증표 및 command_id
        R->>R: 인증 / 서명 / 대상 / 범위 검사
        alt 격리 또는 네트워크 차단
            R->>RB: 명령 및 격리 정책 기록
            R->>D: 컨테이너 중지
            opt 승인된 네트워크 차단
                R->>D: 지정 네트워크 해제
            end
            R->>D: 실제 상태 확인
        else 격리 해제
            R->>D: 필요한 네트워크 복구 및 확인
            R->>RB: 검증된 격리 해제
        end
        R->>RB: 실제 결과 기록
        R-->>L: 명령 결과
        L->>LB: 조치 결과 및 성공 시 사건 상태 갱신
        L-->>A: 결과
    end
```

승인과 실제 실행은 별개의 요청이다. Runtime에서 허용하지 않는 요청은 거부되며 실행 실패를 성공으로 간주하지 않는다. 실패 분기는 D07, D09 참조.

## LGT-D07. 집행 결과 및 오류 처리

```mermaid
flowchart TD
    S["POST /actions/{aid}/execute"] --> A{"관리자 및 APPROVED?"}
    A -->|아니오| DENY["403 / 409"]
    A -->|예| C["저장된 승인 증표 조회"]
    C --> R["Runtime 보안 API 직접 호출"]
    R --> Q{"응답 유형"}
    Q -->|"성공 응답"| SAVE["Light DB에 명령 결과 기록"]
    Q -->|"503"| LOOK["동일 command_id 조회"]
    LOOK --> FOUND{"조회 성공?"}
    FOUND -->|예| SAVE
    FOUND -->|아니오| UNKNOWN["503: 실행 미확인"]
    Q -->|"기타 HTTP 오류"| ERR["오류 반환"]
    SAVE --> OK{"status = SUCCEEDED?"}
    OK -->|아니오| RET["기록된 결과 반환"]
    OK -->|예| TYPE{"operation = release?"}
    TYPE -->|예| REC["RECOVERY_REVIEW"]
    TYPE -->|아니오| CON["CONTAINED"]
    REC --> RET
    CON --> RET
```

Runtime의 격리 상태와 Docker의 실제 상태는 독립이다. Light는 Runtime 응답/명령 조회 결과를 기록하며 별도의 상시 대조 작업은 구현하지 않았다. Runtime이나 Docker 자체 장애에서는 보안 조치 성공을 보장할 수 없다.

## LGT-D08. ER 다이어그램 — 현재 light.db

```mermaid
erDiagram
    INCIDENTS ||--o{ THREATS : contains
    INCIDENTS ||--o{ ACTIONS : responds
    INCIDENTS {
        TEXT id PK
        TEXT target_id
        TEXT docker_id
        TEXT state
        INTEGER opened_at
    }
    THREATS {
        TEXT event_id PK
        TEXT incident_id FK
        TEXT source
        TEXT fingerprint
        TEXT payload
        INTEGER received_at
    }
    ACTIONS {
        TEXT action_id PK
        TEXT incident_id FK
        TEXT command_id UK
        TEXT operation
        TEXT scope
        TEXT approval
        TEXT claim
        TEXT result
        INTEGER created_at
    }
```

target_id, docker_id, command_id는 Runtime 데이터에 대한 논리 참조이며 DB 간 외래키가 아니다. scope/claim/result/payload는 JSON 문자열이고 시간은 Unix epoch 초다. claim은 GET /actions 응답에서 제외된다. 정책 테이블은 현재 구현되지 않았다.

## LGT-D09. 상태 다이어그램 — 승인, 사건, 격리

### 조치 승인 상태 (Light의 실제 영속 값)

```mermaid
stateDiagram-v2
    [*] --> PENDING : 제안
    PENDING --> APPROVED : confirm=true
    PENDING --> REJECTED : 관리자 반려
    note right of APPROVED
        집행 별도 요청
        증표는 300초 유효
        만료 시 자동 상태 전이는 없음
    end note
```

APPROVED와 명령의 SUCCEEDED는 동일한 상태가 아니다. 명령 결과는 actions.result에 별도 저장된다.

### 침해 사건 상태 (Light의 실제 영속 값)

```mermaid
stateDiagram-v2
    [*] --> OPEN : 신규 위협 보고
    OPEN --> CONTAINED : 격리 또는 차단 성공
    CONTAINED --> CONTAINED : 추가 격리 또는 차단 성공
    CONTAINED --> RECOVERY_REVIEW : 해제 성공
    OPEN --> RECOVERY_REVIEW : 열린 격리의 해제 성공
    RECOVERY_REVIEW --> CONTAINED : 다시 격리 또는 차단 성공
    RECOVERY_REVIEW --> RECOVERY_REVIEW : 해제 성공
    note right of OPEN
        반려 또는 집행 실패 시
        사건 상태를 자동 변경하지 않음
    end note
```

상태 전이는 현재 코드의 성공 조건 갱신을 나타낸다. 엄격한 사건 상태 머신 검증이나 CLOSED로 전이하는 API는 아직 없다.

### 격리 정책 (Runtime 권위 상태)

```mermaid
stateDiagram-v2
    [*] --> NORMAL
    NORMAL --> QUARANTINED : 승인된 격리 정책 기록
    QUARANTINED --> QUARANTINED : 중지 실패 / 확인 불가
    QUARANTINED --> NORMAL : 승인된 해제 및 검증
    note right of QUARANTINED
        일반 시작 및 재시작 차단
        실제 Docker 상태는 별도
    end note
    note right of NORMAL
        해제 자체로 자동 시작하지 않음
    end note
```

격리 정책이 저장되어 있어도 물리 중지가 실패할 수 있다. Docker root나 외부 CLI가 이 애플리케이션의 정책을 우회할 수 있다.

## LGT-D10. Core 장애 중 독립 집행 — 검증된 시나리오

```mermaid
sequenceDiagram
    actor A as 관리자 / CI
    participant C as Watari Core
    participant L as Light
    participant R as Runtime
    participant D as Docker Engine
    A->>C: 시험 컨테이너 등록
    C->>R: 운영 등록
    A->>C: Core 중지
    Note over C: OFFLINE
    A->>L: 시험용 위협 보고
    A->>L: 격리 조치 제안
    A->>L: 승인 전 집행
    L-->>A: 409
    A->>L: 명시 승인 및 집행
    L->>R: 승인 증표 전달
    R->>D: 등록된 컨테이너 중지
    D-->>R: EXITED 확인
    R-->>L: SUCCEEDED
    L-->>A: 결과
    A->>C: Core 재실행
    A->>C: 일반 시작 요청
    C->>R: 시작 요청
    R-->>C: 409 격리 중
    C-->>A: 거부
```

실제 CI의 일회용 Alpine 컨테이너 기반 시험을 표현한다. 실제 침입 탐지나 실제 Ringo/Misa 전체 그룹 격리 시험은 아니다. Runtime, Light, Docker가 정상 상태인 경우에만 Core 독립 집행이 성립한다.

## 추적성 및 검증

| 다이어그램 | 코드 / 시험 |
|---|---|
| D01–D04 | [compose.yaml](../../compose.yaml), [main.py](../../light/main.py), [service.py](../../light/service.py), [common.py](../../watari_common/common.py) |
| D05–D09 | [Light 구현](../../light/service.py), [Runtime 구현](../../runtime_controller/service.py), [test_runtime.py](../../tests/test_runtime.py), [test_integration.py](../../tests/test_integration.py) |
| D10 | [compose_smoke.py](../../tests/compose_smoke.py), [CI 49518549057](https://github.com/taegyu-heo-bigstar/watari/actions/runs/49518549057) |

정책 엔진, 사건 종결, 자동 대응, 호스트 PID 제어는 현 구현 범위 밖이다. 문서 추가는 새 기능 구현 또는 신규 시험 수행을 의미하지 않는다.
