# Watari — Sequence Diagrams

| 항목 | 값 |
|---|---|
| 문서 ID | WATARI-SD-001 |
| 제품 버전 | 0.0.1 (MVP) |
| 문서 개정 | Rev. 3 |
| 작성일 | 2026-12-15 |
| 상태 | 설계 초안; 구현 및 시험 미수행 |

## 1. 원칙 및 추적

Runtime은 독립 실행 계층, Light는 보안 승인/집행 요청 소유자다. Core는 정상 운영, Ryuzaki는 읽기 전용. DB별 소유권과 상태는 ERD/SDS 참조. SD-01~13 기존 시나리오를 개정, SD-14~16 신규.

### SD-01 등록 및 해제 (AT-02,11)
![SD-01 등록 및 해제 (AT-02,11)](diagrams/images/Watari_Sequence_Diagram_v0.0.1/01.png)

[Mermaid source](diagrams/sources/Watari_Sequence_Diagram_v0.0.1/01.mmd)

### SD-02 일반 시작/중지/재시작 (AT-02,24)
![SD-02 일반 시작/중지/재시작 (AT-02,24)](diagrams/images/Watari_Sequence_Diagram_v0.0.1/02.png)

[Mermaid source](diagrams/sources/Watari_Sequence_Diagram_v0.0.1/02.mmd)

### SD-03 상태 및 큐 조회 (AT-14)
![SD-03 상태 및 큐 조회 (AT-14)](diagrams/images/Watari_Sequence_Diagram_v0.0.1/03.png)

[Mermaid source](diagrams/sources/Watari_Sequence_Diagram_v0.0.1/03.mmd)

### SD-04 연결 변경 (AT-04,07)
![SD-04 연결 변경 (AT-04,07)](diagrams/images/Watari_Sequence_Diagram_v0.0.1/04.png)

[Mermaid source](diagrams/sources/Watari_Sequence_Diagram_v0.0.1/04.mmd)

### SD-05 공유 추론 (AT-03,05,16)
![SD-05 공유 추론 (AT-03,05,16)](diagrams/images/Watari_Sequence_Diagram_v0.0.1/05.png)

[Mermaid source](diagrams/sources/Watari_Sequence_Diagram_v0.0.1/05.mmd)

### SD-06 모델 등록 (AT-12)
![SD-06 모델 등록 (AT-12)](diagrams/images/Watari_Sequence_Diagram_v0.0.1/06.png)

[Mermaid source](diagrams/sources/Watari_Sequence_Diagram_v0.0.1/06.mmd)

### SD-07 분석 이벤트 (AT-13)
![SD-07 분석 이벤트 (AT-13)](diagrams/images/Watari_Sequence_Diagram_v0.0.1/07.png)

[Mermaid source](diagrams/sources/Watari_Sequence_Diagram_v0.0.1/07.mmd)

### SD-08 Light 보안 대응 (AT-08,09,20,22)
![SD-08 Light 보안 대응 (AT-08,09,20,22)](diagrams/images/Watari_Sequence_Diagram_v0.0.1/08.png)

[Mermaid source](diagrams/sources/Watari_Sequence_Diagram_v0.0.1/08.mmd)

### SD-09 복구 및 격리 해제 (AT-09,26)
![SD-09 복구 및 격리 해제 (AT-09,26)](diagrams/images/Watari_Sequence_Diagram_v0.0.1/09.png)

[Mermaid source](diagrams/sources/Watari_Sequence_Diagram_v0.0.1/09.mmd)

### SD-10 Core 복구 (AT-06,11)
![SD-10 Core 복구 (AT-06,11)](diagrams/images/Watari_Sequence_Diagram_v0.0.1/10.png)

[Mermaid source](diagrams/sources/Watari_Sequence_Diagram_v0.0.1/10.mmd)

### SD-11 일반 연결 해제 (AT-17)
![SD-11 일반 연결 해제 (AT-17)](diagrams/images/Watari_Sequence_Diagram_v0.0.1/11.png)

[Mermaid source](diagrams/sources/Watari_Sequence_Diagram_v0.0.1/11.mmd)

### SD-12 Agent 조사 (AT-18,19)
![SD-12 Agent 조사 (AT-18,19)](diagrams/images/Watari_Sequence_Diagram_v0.0.1/12.png)

[Mermaid source](diagrams/sources/Watari_Sequence_Diagram_v0.0.1/12.mmd)

### SD-13 분석 메타데이터 삭제 (AT-21)
![SD-13 분석 메타데이터 삭제 (AT-21)](diagrams/images/Watari_Sequence_Diagram_v0.0.1/13.png)

[Mermaid source](diagrams/sources/Watari_Sequence_Diagram_v0.0.1/13.mmd)

### SD-14 Core 장애 중 독립 집행 (AT-22)
![SD-14 Core 장애 중 독립 집행 (AT-22)](diagrams/images/Watari_Sequence_Diagram_v0.0.1/14.png)

[Mermaid source](diagrams/sources/Watari_Sequence_Diagram_v0.0.1/14.mmd)

### SD-15 경쟁 및 Controller 장애 (AT-23~25)
![SD-15 경쟁 및 Controller 장애 (AT-23~25)](diagrams/images/Watari_Sequence_Diagram_v0.0.1/15.png)

[Mermaid source](diagrams/sources/Watari_Sequence_Diagram_v0.0.1/15.mmd)

### SD-16 보안 네트워크 차단 (AT-26)
![SD-16 보안 네트워크 차단 (AT-26)](diagrams/images/Watari_Sequence_Diagram_v0.0.1/16.png)

[Mermaid source](diagrams/sources/Watari_Sequence_Diagram_v0.0.1/16.mmd)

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

## Rev. 3 책임 변경

Watari는 관리 계층(watari-core)과 권한 제한 실행 계층(kira-task-force)을 소유한다. Runtime Controller는 Kira Task Force의 기술적 역할명이다. Core는 운영 상태 조회·연결·데이터 관리를 유지하되 위협 탐지 및 보고 권한을 갖지 않는다. Ryuzaki가 RuleDetector(30초 대기 후 반복, 전체 등록 목록)와 Investigator(60초 대기 후 반복, 앞 20개)를 서로 다른 작업 루프에서 실행한다. 둘은 Runtime의 읽기 API와 별도 Light 보고 토큰을 사용하며, 규칙 큐는 ryuzaki.db에 저장된다. 출처는 ryuzaki_rule / ryuzaki_agent이며 기존 보고 이력의 core / ryuzaki는 변경하지 않는다. 전체 Ryuzaki 중단 시 두 탐지가 모두 중단되지만 Agent/LLM 장애가 규칙 루프를 직접 중단시키지 않는다. Light의 Core 독립 집행 및 Runtime 단독 Docker Socket은 유지한다. 기존 요구사항 ID는 추적성 보존을 위해 유지한다. 이 문서는 목표 설계이며 미구현 기능은 [구현 현황](IMPLEMENTATION.md) 참조.


## Implementation addendum

Version query: Core → Runtime → exact Docker container Image ID → image labels → Runtime DB → Core. Recovery review does not replay original command. Light captures policy revision on approval and Ryuzaki retains failed report submissions. See [version contract](VERSIONING.md).
