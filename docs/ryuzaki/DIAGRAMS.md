# Ryuzaki — 기능 및 구조 다이어그램

| 항목 | 값 |
|---|---|
| 문서 ID | RYZ-DIA-001 |
| 제품 버전 | v0.0.1 Development Preview |
| 작성일 | 2026-12-15 |
| 기준 | AS-IS Rev. 3, 기존 검증 근거 별도 표기 |
| 관련 문서 | [구현 현황](README.md) · [API](API.md) · [Light 다이어그램](../light/DIAGRAMS.md) |

Mermaid 기반 다이어그램이다. 기능 분해도와 컴포넌트도는 논리적 책임을 표현하며 실제 클래스·파일과 일대일 대응하지 않는다. 클래스 다이어그램은 현재 코드에 존재하는 주요 클래스를 사용한다. 향후 설계와 현재 구현을 혼동하지 않는다.

## RYZ-D01. 시스템 컨텍스트 / 권한 경계

![RYZ-D01. 시스템 컨텍스트 / 권한 경계](../diagrams/images/ryuzaki/DIAGRAMS/01.png)

[Mermaid source](../diagrams/sources/ryuzaki/DIAGRAMS/01.mmd)

Ryuzaki는 Core의 관측 API를 경유하지 않고 Runtime에서 직접 읽는다. 모델 서버는 선택 사항이며 기본 Compose에 포함되지 않는다. Ryuzaki에는 Docker Socket, 임의 셸, 컨테이너 제어, 보안 승인 권한이 없다.

## RYZ-D02. 기능 분해도 (FBD)

![RYZ-D02. 기능 분해도 (FBD)](../diagrams/images/ryuzaki/DIAGRAMS/02.png)

[Mermaid source](../diagrams/sources/ryuzaki/DIAGRAMS/02.mmd)

| 기능 | 실제 구현 근거 |
|---|---|
| F1 | main.py: poll, lifespan; service.py: investigate 라우트 |
| F2 | Investigator.investigate, default_planner, LocalModelPlanner.__call__ |
| F3 | Investigator.investigate의 event 구성 및 Light Client.call |
| F4 | authorize, ident, LocalModelPlanner의 입력/출력 제약 및 main.py의 오류 처리 |

## RYZ-D03. 컴포넌트 및 배포 구조

![RYZ-D03. 컴포넌트 및 배포 구조](../diagrams/images/ryuzaki/DIAGRAMS/03.png)

[Mermaid source](../diagrams/sources/ryuzaki/DIAGRAMS/03.mmd)

단일 Uvicorn worker. 자체 영속 규칙 보고 DB를 사용한다. 별도 모델 컨테이너는 없다. 기본값은 휴리스틱이며, URL과 모델명 설정 시에만 LocalModelPlanner를 사용한다. Agent 자동/수동 조사 사이의 별도 잠금은 없으며 규칙 자동/수동 poll은 RuleDetector 잠금으로 직렬화한다.

## RYZ-D04. 클래스 다이어그램

![RYZ-D04. 클래스 다이어그램](../diagrams/images/ryuzaki/DIAGRAMS/04.png)

[Mermaid source](../diagrams/sources/ryuzaki/DIAGRAMS/04.mmd)

default_planner는 별도 클래스가 아닌 Investigator의 정적 메서드다. 관측 도구 클래스나 Agent 전용 영속 보고 큐는 아직 없다.

## RYZ-D05. 조사 알고리즘 / 활동 다이어그램

![RYZ-D05. 조사 알고리즘 / 활동 다이어그램](../diagrams/images/ryuzaki/DIAGRAMS/05.png)

[Mermaid source](../diagrams/sources/ryuzaki/DIAGRAMS/05.mmd)

판단은 최초 상태와 마지막으로 성공한 관측에 의존한다. 모델이 finish를 선택하더라도 고정 이상 조건을 무효화하지 않는다. 프로세스 수가 없는 경우 0으로 평가한다. 이 조건은 침입의 증명이 아니다.

## RYZ-D06. 시퀀스 — 주기적 조사와 선택적 LLM

![RYZ-D06. 시퀀스 — 주기적 조사와 선택적 LLM](../diagrams/images/ryuzaki/DIAGRAMS/06.png)

[Mermaid source](../diagrams/sources/ryuzaki/DIAGRAMS/06.mmd)

수동 조사는 관리자 인증을 거쳐 Investigator를 바로 호출하며 자동 poll의 20개 제한이나 격리 대상 건너뛰기 로직을 적용하지 않는다.

## RYZ-D07. 데이터 흐름 / 모델 신뢰 경계

![RYZ-D07. 데이터 흐름 / 모델 신뢰 경계](../diagrams/images/ryuzaki/DIAGRAMS/07.png)

[Mermaid source](../diagrams/sources/ryuzaki/DIAGRAMS/07.mmd)

네트워크 ID와 원시 로그는 모델 입력에 포함하지 않는다. 모델에게 토큰이나 Docker 제어 권한을 전달하지 않는다. 응답을 신뢰하지 않으며 코드에서 action을 검사한다. URL 허용 목록 자체가 네트워크 격리를 보장하지 않는다. Agent 영속 보고 큐 및 장기 기억은 미구현.

## RYZ-D08. 논리적 조사 상태도

![RYZ-D08. 논리적 조사 상태도](../diagrams/images/ryuzaki/DIAGRAMS/08.png)

[Mermaid source](../diagrams/sources/ryuzaki/DIAGRAMS/08.mmd)

이 상태는 함수 실행 흐름을 설명하기 위한 모델이며 실제 enum이나 DB 상태로 저장되지 않는다.

## 추적성 및 검증

| 다이어그램 | 코드 / 시험 |
|---|---|
| D01–D04 | [compose.yaml](../../compose.yaml), [main.py](../../ryuzaki/main.py), [service.py](../../ryuzaki/service.py), [common.py](../../watari_common/common.py) |
| D05–D08 | [service.py](../../ryuzaki/service.py), [docker_adapter.py](../../runtime_controller/docker_adapter.py), [test_agent.py](../../tests/test_agent.py), [test_integration.py](../../tests/test_integration.py) |
| 실행 및 시험 근거 | [CI 49518549057](https://github.com/taegyu-heo-bigstar/watari/death-note/runs/49518549057) |

실제 LLM, 공격 탐지 정확도, 장기 기억 및 복수 관측 도구는 미검증 또는 미구현이다. 다이어그램은 현재 코드 설명용이며 새로운 기능을 구현하거나 기존 SRS를 변경하지 않는다.

## Rev. 3 — 규칙 기반 탐지 추가

RuleDetector (`ryuzaki/rules.py`)는 전체 등록 목록에서 격리 대상 제외 후 dead/restarting/unknown을 탐지한다. 모델이나 Agent를 호출하지 않는다. 규칙 루프는 완료 후 30초 대기, Agent 루프는 완료 후 60초 대기한다. `POST /monitor/poll`은 8102에서 Ryuzaki 관리자 토큰으로 실행한다. 동시 규칙 검사 시 409. 규칙 보고는 `ryuzaki.db`의 pending_reports에 저장하고 `LIGHT_RYUZAKI_RULE_TOKEN`으로 전달한다. Agent는 기존 `LIGHT_RYUZAKI_TOKEN`을 사용한다. 규칙 큐는 전송 실패 후 재시도하고 재시작에도 유지된다. Agent 큐는 여전히 휘발성이다. 두 루프 모두 Core와 독립이나 Ryuzaki 서비스 자체 중단 시 모두 중단된다. [이전 안내](../REV3.md).
