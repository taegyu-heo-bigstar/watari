# Watari — Sequence Diagrams

| 항목 | 값 |
|---|---|
| 문서 ID | WATARI-SD-001 |
| 제품 버전 | 0.0.1 (MVP) |
| 문서 개정 | Rev. 2 |
| 작성일 | 2026-12-15 |
| 상태 | 설계 초안; 구현 및 시험 미수행 |

## 1. 원칙 및 추적

Runtime은 독립 실행 계층, Light는 보안 승인/집행 요청 소유자다. Core는 정상 운영, Ryuzaki는 읽기 전용. DB별 소유권과 상태는 ERD/SDS 참조. SD-01~13 기존 시나리오를 개정, SD-14~16 신규.

### SD-01 등록 및 해제 (AT-02,11)
```mermaid
sequenceDiagram
    actor A as 관리자
    participant W as Core
    participant C as Runtime
    participant D as Docker
    participant B as runtime.db
    A->>W: 사전 생성 대상 등록
    W->>C: 등록 요청
    C->>D: inspect 정확 ID
    C->>B: 권한/중복/격리 검사 및 등록 감사
    C-->>W: 결과
    opt 등록 해제
        W->>C: 등록 해제
        C->>B: 의존/격리 검사 후 UNREGISTERED
        Note over C,D: 컨테이너 삭제 없음
    end
```

### SD-02 일반 시작/중지/재시작 (AT-02,24)
```mermaid
sequenceDiagram
    actor A
    participant W as Core
    participant C as Runtime
    participant B as runtime.db
    participant D as Docker
    A->>W: 운영 명령
    W->>C: 명령 ID 및 대상
    C->>C: 인가 및 MutationGate
    C->>B: 등록/격리/연결/의존성 검사
    alt 허용
        C->>B: 접수 원장
        C->>D: 제어
        C->>D: inspect 실제 상태
        C->>B: 결과 및 감사
    else 거부
        C->>B: 거부 기록
    end
    C-->>W: 결과
    W-->>A: 표시
```

### SD-03 상태 및 큐 조회 (AT-14)
```mermaid
sequenceDiagram
    participant W as Core
    participant C as Runtime
    participant D as Docker
    participant E as Eyes
    W->>C: 제한 상태/로그/통계
    C->>D: inspect/stats/logs
    D-->>C: 관측
    C-->>W: 상태 및 시각
    W->>E: 헬스/큐/모델
    E-->>W: 결과 또는 오류
```

### SD-04 연결 변경 (AT-04,07)
```mermaid
sequenceDiagram
    actor A
    participant W as Core
    participant C as Runtime
    participant B as runtime.db
    participant F as ConfigStore
    participant D as Docker
    participant M as Misa
    A->>W: 새 Eyes 지정
    W->>C: 할당 명령
    C->>C: 인가/격리/호환성/잠금
    C->>F: 기존 설정 백업
    C->>B: 목표 PENDING
    C->>F: 승인 경로 파일 교체
    C->>D: 해당 Misa 재시작
    C->>M: 실제 연결 확인
    alt 검증 성공
        C->>B: APPLIED
    else 실패
        C->>F: 복원 시도
        C->>D: 필요한 재시작 및 검증
        C->>B: FAILED 및 복원 결과
    end
    C-->>W: 결과
```

### SD-05 공유 추론 (AT-03,05,16)
```mermaid
sequenceDiagram
    participant R1 as Ringo 1
    participant M1 as Misa 1
    participant M2 as Misa 2
    participant E as Eyes API
    participant Q as bounded FIFO
    participant I as Worker
    I->>I: 모델 한 번 적재
    R1-->>M1: 영상
    par 요청 A
        M1->>E: 추론 요청 A
        E->>Q: 유효한 요청 A
    and 요청 B
        M2->>E: 추론 요청 B
        E->>Q: 유효한 요청 B
    end
    loop FIFO 도착 순서
        I->>Q: 만료되지 않은 요청
        I->>I: 추론
        I-->>E: request_id 및 결과
        alt 요청 A
            E-->>M1: 결과 A
        else 요청 B
            E-->>M2: 결과 B
        end
    end
    Note over E,Q: 포화/만료 시 오류, 실제 반환은 해당 클라이언트
```

### SD-06 모델 등록 (AT-12)
```mermaid
sequenceDiagram
    actor A
    participant W as Core
    participant B as watari.db
    participant E as Eyes
    A->>W: 모델 ID/버전/경로 등록
    W->>W: 허용 경로 및 해시 확인
    W->>B: 메타데이터 저장
    E->>E: 운영자가 설정한 RO 경로 모델 적재
    W->>E: 보고된 모델 조회
    W->>B: 관측 매핑 저장
```

### SD-07 분석 이벤트 (AT-13)
```mermaid
sequenceDiagram
    participant M as Misa
    participant W as Core
    participant B as watari.db
    M->>W: 선택 이벤트 ID/요약
    W->>B: 멱등 검사 및 저장
    W-->>M: 결과
    Note over M,W: 타임아웃 시 제한 재시도, 영상 분석 지속
```

### SD-08 Light 보안 대응 (AT-08,09,20,22)
```mermaid
sequenceDiagram
    actor A as 관리자
    participant W as Core RuleMonitor
    participant R as Ryuzaki
    participant L as Light
    participant LB as light.db
    participant C as Runtime
    participant CB as runtime.db
    participant D as Docker
    W->>L: 정적 위협 보고
    R->>L: 동적 근거 보고
    L->>LB: 인증 검증/중복 제거/사건
    L->>C: 영향 대상/현재 상태 조회
    L-->>A: 독립 화면에서 조치 범위
    alt 승인
        A->>L: 승인
        L->>LB: 승인 및 고정 action ID
        L->>C: 승인 증표와 command ID 직접 제출
        C->>C: 권한/대상/버전/잠금 검사
        C->>CB: 격리 및 명령 접수 영속
        C->>D: 컨테이너 중지
        C->>D: inspect 실제 결과
        C->>CB: 성공/실패/미확인
        C-->>L: 결과
        L->>C: 독립 상태 재확인
        L->>LB: 사건 대응 기록
    else 반려
        A->>L: 반려
        L->>LB: 반려 기록
    end
```

### SD-09 복구 및 격리 해제 (AT-09,26)
```mermaid
sequenceDiagram
    actor A
    participant L as Light
    participant C as Runtime
    participant B as runtime.db
    participant D as Docker
    A->>L: 원인 제거 증거 및 해제 승인
    L->>C: 승인된 해제 요청
    C->>B: 열린 격리 및 범위 검사
    C->>D: 필요한 승인된 연결 복구 확인
    alt 검증 성공
        C->>B: 격리 닫기
    else 실패
        C->>B: 열린 격리 유지
    end
    C-->>L: 결과
    Note over C,D: 해제 자체로 자동 시작 없음
```

### SD-10 Core 복구 (AT-06,11)
```mermaid
sequenceDiagram
    participant W as Core
    participant C as Runtime
    participant L as Light
    W->>W: 재시작 및 자체 DB 검사
    W->>C: 권위 등록/연결/격리 조회
    W->>L: 사건/보안 기록 조회
    W->>W: 대조 및 불일치 표시
    Note over W,C: 기존 컨테이너 자동 시작 없음
```

### SD-11 일반 연결 해제 (AT-17)
```mermaid
sequenceDiagram
    participant W as Core
    participant C as Runtime
    participant D as Docker
    participant F as ConfigStore
    participant B as runtime.db
    W->>C: 선택 Misa 연결 해제
    C->>C: 일반 권한/격리/범위 검사
    C->>D: 해당 Misa 중지 및 확인
    alt 정지 확인
        C->>F: 선택 연결 설정 제거 및 검증
        C->>B: DISCONNECTED 또는 실패
    else 정지 미확인
        C->>B: FAILED 또는 UNKNOWN
    end
    C-->>W: 결과
    Note over C,B: 필수 연결 미할당 상태에서 시작 거부
```

### SD-12 Agent 조사 (AT-18,19)
```mermaid
sequenceDiagram
    participant R as Ryuzaki
    participant W as Core
    participant C as Runtime
    participant L as Light
    R->>W: 허용 관측 자료
    loop 제한된 조사 예산
        R->>R: 가설 및 읽기 도구 선택
        R->>C: 제한 관측
        C-->>R: 마스킹 자료
    end
    R->>L: 근거/확신도/불확실성 보고
    Note over R,L: AI 출력은 승인 또는 실행 명령이 아님
```

### SD-13 분석 메타데이터 삭제 (AT-21)
```mermaid
sequenceDiagram
    actor A
    participant W as Core
    participant B as watari.db
    A->>W: 삭제 범위 및 확인
    W->>B: 범위/건수 검증
    W-->>A: 최종 확인
    A->>W: 명시 확인
    W->>B: 삭제 및 감사 단일 트랜잭션
    B-->>W: commit 또는 rollback
    W-->>A: 실제 결과
    Note over W,B: 운영/보안/감사 기록 보존
```

### SD-14 Core 장애 중 독립 집행 (AT-22)
```mermaid
sequenceDiagram
    actor A as 관리자
    participant W as Core offline
    participant L as Light
    participant C as Runtime
    participant B as runtime.db
    participant D as Docker
    Note over W: Core 중단; 경로 미사용
    A->>L: 독립 인증 및 사건 승인
    L->>L: light.db에 승인 저장
    L->>C: 승인된 보안 명령
    C->>B: 격리 먼저 영속화
    C->>D: 중지 및 검증
    C->>B: 결과 기록
    C-->>L: 결과
    L-->>A: 확인된 결과
```

### SD-15 경쟁 및 Controller 장애 (AT-23~25)
```mermaid
sequenceDiagram
    participant W as Core
    participant L as Light
    participant C as Runtime
    participant B as runtime.db
    participant D as Docker
    L->>C: 승인 격리 요청
    C->>C: 변경 직렬화
    C->>B: 격리와 접수 commit
    W->>C: 일반 시작 요청
    C->>D: 중지
    C-->>W: 격리 때문에 거부
    alt 응답 유실
        L->>C: 동일 command ID 조회
        C->>B: 원장 조회
        C->>D: 필요 시 실제 상태 대조
        C-->>L: 확인 결과 또는 UNKNOWN
    else DB/Controller 불가
        Note over C,D: 신규 변경 fail-closed
    end
```

### SD-16 보안 네트워크 차단 (AT-26)
```mermaid
sequenceDiagram
    actor A
    participant L as Light
    participant C as Runtime
    participant B as runtime.db
    participant D as Docker
    A->>L: 대상/전용 네트워크/영향 범위 승인
    L->>C: 범위 고정 요청
    C->>B: 격리 및 명령 접수
    C->>D: 대상 컨테이너 중지 및 검증
    C->>D: 승인 네트워크만 분리
    C->>D: inspect 연결 및 실행 상태
    alt 모두 검증됨
        C->>B: SUCCEEDED
    else 실패/미확인
        C->>B: FAILED/UNKNOWN 및 격리 유지
    end
    C-->>L: 결과
    Note over C,D: 호스트 방화벽 및 임의 PID 제어 없음
```

## 2. 검증 및 제약

Controller는 각 변경 단계 인가 및 정확한 ID 검증, 유한 타임아웃, 원장 멱등을 수행한다. 다이어그램은 논리 흐름으로 모든 예외의 분기를 표현하지 않는다. Core 장애 독립성은 Light/Controller/Docker 및 필요한 영속 볼륨의 정상 조건에서만 성립. Docker 외부 관리자 조작, 호스트 장애, 전체 Compose 종료는 보장 밖이다. Mermaid 렌더링 및 실제 시험은 미수행.

## 기술 근거

- Docker daemon 접근 보호: https://docs.docker.com/engine/security/protect-access/
- Docker 권한 제어: https://docs.docker.com/engine/extend/plugins_authorization/
- Docker SDK: https://docker-py.readthedocs.io/en/stable/containers.html
- Docker 네트워크: https://docs.docker.com/engine/network/
- SQLite FK: https://www.sqlite.org/foreignkeys.html
- NIST SP 800-61r3: https://csrc.nist.gov/pubs/sp/800/61/r3/final (탐지·대응·복구 책임 분리의 참고, 준수 인증 아님)
- OWASP Agentic AI: https://genai.owasp.org/ (에이전트 최소 권한 참고)
