# Ryuzaki — 기능 및 구조 다이어그램

| 항목 | 값 |
|---|---|
| 문서 ID | RYZ-DIA-001 |
| 제품 버전 | v0.0.1 Development Preview |
| 작성일 | 2026-12-15 |
| 기준 | AS-IS 구현, [6db4289](https://github.com/taegyu-heo-bigstar/watari/commit/6db42894153536edc6ad7ce79f0934653716fb35) |
| 관련 문서 | [구현 현황](README.md) · [API](API.md) · [Light 다이어그램](../light/DIAGRAMS.md) |

Mermaid 기반 다이어그램이다. 기능 분해도와 컴포넌트도는 논리적 책임을 표현하며 실제 클래스·파일과 일대일 대응하지 않는다. 클래스 다이어그램은 현재 코드에 존재하는 주요 클래스를 사용한다. 향후 설계와 현재 구현을 혼동하지 않는다.

## RYZ-D01. 시스템 컨텍스트 / 권한 경계

```mermaid
flowchart LR
    A["관리자"] -->|"수동 조사 POST"| R
    subgraph W["Watari 배포 환경"]
        C["Watari Core<br/>규칙 기반 감시"]
        R["Ryuzaki<br/>읽기 전용 위협 조사"]
        L["Light<br/>사건 관리 및 대응"]
        T["Runtime Controller"]
        R -->|"등록·상태·관측 GET"| T
        T -->|"구조화 관측 결과"| R
        R -->|"위협 보고 POST"| L
        C -->|"정적 위협 보고"| L
        L -->|"승인된 보안 조치"| T
    end
    R -->|"선택적 모델 질의"| O["별도 Ollama 호환 서버"]
    T -->|"유일한 Docker 접근"| D["Docker Engine"]
    D --- M["등록된 Ringo / Misa-Misa / Eyes"]
```

Ryuzaki는 Core의 관측 API를 경유하지 않고 Runtime에서 직접 읽는다. 모델 서버는 선택 사항이며 기본 Compose에 포함되지 않는다. Ryuzaki에는 Docker Socket, 임의 셸, 컨테이너 제어, 보안 승인 권한이 없다.

## RYZ-D02. 기능 분해도 (FBD)

```mermaid
flowchart TD
    R["Ryuzaki"]
    R --> F1["F1 조사 시작"]
    R --> F2["F2 관측 및 판단"]
    R --> F3["F3 위협 보고"]
    R --> F4["F4 접근 제어 및 오류 처리"]
    F1 --> F11["주기적 poll"]
    F1 --> F12["관리자 수동 조사"]
    F11 --> F13["등록 목록 앞 20개<br/>격리 대상 제외"]
    F2 --> F21["등록 대상 상태 조회"]
    F2 --> F22["Planner 선택"]
    F22 --> F221["기본 휴리스틱"]
    F22 --> F222["선택적 로컬 LLM"]
    F2 --> F23["최대 3회 행동 선택"]
    F23 --> F231["observe"]
    F23 --> F232["report"]
    F23 --> F233["finish"]
    F2 --> F24["고정 이상 조건 확인"]
    F3 --> F31["증거·불확실성·심각도 구성"]
    F3 --> F32["event_id 해시 생성"]
    F3 --> F33["Light 보고 전송"]
    F4 --> F41["관리자 및 서비스 토큰"]
    F4 --> F42["모델 출력 검증"]
    F4 --> F43["주기적 조사 오류 로깅"]
```

| 기능 | 실제 구현 근거 |
|---|---|
| F1 | main.py: poll, lifespan; service.py: investigate 라우트 |
| F2 | Investigator.investigate, default_planner, LocalModelPlanner.__call__ |
| F3 | Investigator.investigate의 event 구성 및 Light Client.call |
| F4 | authorize, ident, LocalModelPlanner의 입력/출력 제약 및 main.py의 오류 처리 |

## RYZ-D03. 컴포넌트 및 배포 구조

```mermaid
flowchart TB
    OP["관리자 HTTP client"]
    subgraph H["Docker Host"]
        OP -->|"loopback 8102 → 8000"| API
        subgraph RC["ryuzaki 컨테이너"]
            API["FastAPI create_app"]
            MAIN["main.py<br/>초기화 및 lifespan"]
            POLL["poll / monitor"]
            INV["Investigator"]
            PLAN["default_planner 또는 LocalModelPlanner"]
            HTTP["공통 HTTP Client"]
            API --> INV
            MAIN --> POLL
            MAIN --> INV
            POLL --> INV
            INV --> PLAN
            INV --> HTTP
        end
        subgraph N["management 네트워크"]
            RT["runtime:8000"]
            LT["light:8000"]
        end
        HTTP --> RT
        HTTP --> LT
    end
    PLAN -.->|"선택적 HTTP /api/generate"| MODEL["별도 모델 서버"]
```

단일 Uvicorn worker. 자체 영속 DB 및 별도 모델 컨테이너가 없다. 기본값은 휴리스틱이며, URL과 모델명 설정 시에만 LocalModelPlanner를 사용한다. poll과 수동 조사 사이를 직렬화하는 별도 작업 잠금은 현재 구현에 없다.

## RYZ-D04. 클래스 다이어그램

```mermaid
classDiagram
    direction LR
    class Investigator {
        +runtime
        +light
        +planner
        +default_planner(state, observations)
        +investigate(sid)
    }
    class LocalModelPlanner {
        +url
        +model
        +transport
        +__call__(state, observations)
    }
    class Client {
        +url
        +token
        +transport
        +call(method, path, body)
    }
    class FastAPI
    Investigator --> Client : runtime client
    Investigator --> Client : light client
    Investigator ..> LocalModelPlanner : optional callable
    FastAPI ..> Investigator : route closure
```

default_planner는 별도 클래스가 아닌 Investigator의 정적 메서드다. 관측 도구 클래스나 독립 보고 큐는 아직 없다.

## RYZ-D05. 조사 알고리즘 / 활동 다이어그램

```mermaid
flowchart TD
    S["조사 시작"] --> V["sid 검증"]
    V --> I["Runtime: 최초 상태 조회"]
    I --> INIT["observations = 빈 목록<br/>model_report = false"]
    INIT --> B{"행동 선택 횟수 3회 미만?"}
    B -->|예| P["Planner 호출"]
    P --> A{"선택 행동"}
    A -->|observe| O["Runtime 관측 조회"]
    O --> Q{"관측 성공?"}
    Q -->|예| AP["관측 목록에 추가"] --> B
    Q -->|"503"| J
    Q -->|"기타 오류"| ERR["HTTP 오류 / 주기적 조사 로그"]
    A -->|report| FLAG["model_report = true"] --> J
    A -->|finish| J
    A -->|"허용 외 행동"| ERR
    P -.->|"모델 오류 또는 잘못된 응답"| ERR
    B -->|아니오| J["최초 상태와 마지막 관측 평가"]
    J --> AB{"dead / restarting / unknown<br/>또는 process_count > 50?"}
    AB -->|예| MED["심각도 medium"]
    AB -->|아니오| M{"model_report?"}
    M -->|예| LOW["심각도 low"]
    M -->|아니오| END["보고 없이 종료"]
    MED --> EV["event_id 및 증거·불확실성 구성"]
    LOW --> EV
    EV --> SEND["Light POST /threats"]
    SEND --> RES["incident_id 포함 응답"]
    SEND -.->|"보고 실패"| ERR
```

판단은 최초 상태와 마지막으로 성공한 관측에 의존한다. 모델이 finish를 선택하더라도 고정 이상 조건을 무효화하지 않는다. 프로세스 수가 없는 경우 0으로 평가한다. 이 조건은 침입의 증명이 아니다.

## RYZ-D06. 시퀀스 — 주기적 조사와 선택적 LLM

```mermaid
sequenceDiagram
    participant P as poll / lifespan
    participant I as Investigator
    participant R as Runtime
    participant D as Docker Adapter
    participant M as Optional LLM
    participant L as Light
    P->>R: GET /instances
    R-->>P: 등록 인스턴스 목록
    loop 앞 20개 항목
        alt 격리되지 않은 대상
            P->>I: investigate(sid)
            I->>R: GET /instances/{sid}
            R-->>I: 최초 상태
            loop 최대 3회 (조기 종료 가능)
                opt LocalModelPlanner 설정
                    I->>M: 제한된 구조화 관측 데이터
                    M-->>I: action JSON
                end
                alt observe
                    I->>R: GET /observations/{sid}
                    R->>D: inspect / stats / top
                    D-->>R: 상태·메모리·프로세스 수 등
                    R-->>I: 관측 결과
                else report 또는 finish
                    Note over I: 조사 반복 종료
                end
            end
            opt 고정 이상 조건 또는 model_report
                I->>L: POST /threats
                L-->>I: incident_id
            end
            I-->>P: 조사 결과 또는 오류
        else 격리 대상
            Note over P: 자동 조사 생략
        end
    end
    Note over P: 사이클 완료 후 60초 대기
```

수동 조사는 관리자 인증을 거쳐 Investigator를 바로 호출하며 자동 poll의 20개 제한이나 격리 대상 건너뛰기 로직을 적용하지 않는다.

## RYZ-D07. 데이터 흐름 / 모델 신뢰 경계

```mermaid
flowchart LR
    RT["Runtime 상태 및 관측"] --> I["Investigator<br/>메모리 내 조사 상태"]
    I --> FILTER["허용 필드 추출<br/>status, health, process_count, memory_bytes"]
    FILTER -->|"선택적"| LLM["로컬 모델"]
    LLM --> VALID["JSON 스키마 및 action allowlist"]
    VALID -->|"observe / report / finish"| I
    VALID -->|"오류"| STOP["조사 오류"]
    I --> REPORT["event_id / target_id / docker_id<br/>severity / evidence / uncertainty"]
    REPORT --> LIGHT["Light DB에 보고 저장"]
```

네트워크 ID와 원시 로그는 모델 입력에 포함하지 않는다. 모델에게 토큰이나 Docker 제어 권한을 전달하지 않는다. 응답을 신뢰하지 않으며 코드에서 action을 검사한다. URL 허용 목록 자체가 네트워크 격리를 보장하지 않는다. 영속 보고 큐 및 장기 기억은 미구현.

## RYZ-D08. 논리적 조사 상태도

```mermaid
stateDiagram-v2
    [*] --> Initializing
    Initializing --> Planning : 상태 조회 성공
    Initializing --> Error : 입력 또는 조회 실패
    Planning --> Observing : observe
    Observing --> Planning : 관측 성공
    Observing --> Evaluating : 503
    Observing --> Error : 기타 오류
    Planning --> Evaluating : report / finish / 예산 소진
    Planning --> Error : 잘못된 행동 / 모델 오류
    Evaluating --> Reporting : 이상 조건 또는 report
    Evaluating --> Completed : 보고 없음
    Reporting --> Completed : Light 접수
    Reporting --> Error : 보고 실패
    Completed --> [*]
    Error --> [*]
```

이 상태는 함수 실행 흐름을 설명하기 위한 모델이며 실제 enum이나 DB 상태로 저장되지 않는다.

## 추적성 및 검증

| 다이어그램 | 코드 / 시험 |
|---|---|
| D01–D04 | [compose.yaml](../../compose.yaml), [main.py](../../ryuzaki/main.py), [service.py](../../ryuzaki/service.py), [common.py](../../watari_common/common.py) |
| D05–D08 | [service.py](../../ryuzaki/service.py), [docker_adapter.py](../../runtime_controller/docker_adapter.py), [test_agent.py](../../tests/test_agent.py), [test_integration.py](../../tests/test_integration.py) |
| 실행 및 시험 근거 | [CI 49518549057](https://github.com/taegyu-heo-bigstar/watari/actions/runs/49518549057) |

실제 LLM, 공격 탐지 정확도, 장기 기억 및 복수 관측 도구는 미검증 또는 미구현이다. 다이어그램은 현재 코드 설명용이며 새로운 기능을 구현하거나 기존 SRS를 변경하지 않는다.
