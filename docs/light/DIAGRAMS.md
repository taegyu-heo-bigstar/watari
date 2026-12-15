# Light — 기능 및 구조 다이어그램

| 항목 | 값 |
|---|---|
| 문서 ID | LGT-DIA-001 |
| 제품 버전 | v0.0.1 Development Preview |
| 작성일 | 2026-12-15 |
| 기준 | AS-IS Rev. 3, 기존 검증 근거 별도 표기 |
| 관련 문서 | [구현 현황](README.md) · [API](API.md) · [Ryuzaki 다이어그램](../ryuzaki/DIAGRAMS.md) |

기능 분해 및 컴포넌트는 논리적 책임을 나타내며 현재 코드는 service.py의 create_app 내부 라우트 함수로 구현되어 있다. 별도의 PolicyEngine, IncidentManager 등의 클래스가 존재한다고 간주하지 않는다.

## LGT-D01. 시스템 컨텍스트 / 권한 경계

![LGT-D01. 시스템 컨텍스트 / 권한 경계](../diagrams/images/light/DIAGRAMS/01.png)

[Mermaid source](../diagrams/sources/light/DIAGRAMS/01.mmd)

Light는 Core의 일반 운영 권한을 사용하지 않으며, 자체 인증 경로에서 승인된 보안 명령을 Runtime으로 전달한다. Runtime만 물리적 Docker 제어 권한을 갖는다.

## LGT-D02. 기능 분해도 (FBD)

![LGT-D02. 기능 분해도 (FBD)](../diagrams/images/light/DIAGRAMS/02.png)

[Mermaid source](../diagrams/sources/light/DIAGRAMS/02.mmd)

| 기능 | 실제 소스 근거 |
|---|---|
| F1–F2 | report, incidents, incident |
| F3 | propose |
| F4 | approve, reject |
| F5–F6 | execute, get_action, Runtime.security |

자동 위협 수준별 정책, 정책 CRUD, 자동 복구 판정 및 사건 종결은 아직 구현되지 않았다.

## LGT-D03. 컴포넌트 및 배포 구조

![LGT-D03. 컴포넌트 및 배포 구조](../diagrams/images/light/DIAGRAMS/03.png)

[Mermaid source](../diagrams/sources/light/DIAGRAMS/03.mmd)

라우트 그룹은 논리적 구분이며 물리적으로 별도 서비스/클래스가 아니다. 관리자 인증은 토큰 기반이고 별도의 로그인/세션 웹 UI는 아직 없다.

## LGT-D04. 클래스 및 코드 의존 관계

![LGT-D04. 클래스 및 코드 의존 관계](../diagrams/images/light/DIAGRAMS/04.png)

[Mermaid source](../diagrams/sources/light/DIAGRAMS/04.mmd)

Report와 Proposal은 Pydantic 모델이며, 보고/조치 핸들러는 create_app 내부 함수다. DB와 Client는 watari_common에서 제공한다.

## LGT-D05. 위협 접수 및 사건 통합 — 활동 다이어그램

![LGT-D05. 위협 접수 및 사건 통합 — 활동 다이어그램](../diagrams/images/light/DIAGRAMS/05.png)

[Mermaid source](../diagrams/sources/light/DIAGRAMS/05.mmd)

원본 지문은 출처와 보고 본문을 기준으로 생성한다. 실제 등록 정보는 Runtime에서 확인하며, 보고만으로는 자동 대응하지 않는다. 사건 및 보고 쓰기는 Light DB 트랜잭션 내에서 수행한다.

## LGT-D06. 보안 집행 — 시퀀스 다이어그램

![LGT-D06. 보안 집행 — 시퀀스 다이어그램](../diagrams/images/light/DIAGRAMS/06.png)

[Mermaid source](../diagrams/sources/light/DIAGRAMS/06.mmd)

승인과 실제 실행은 별개의 요청이다. Runtime에서 허용하지 않는 요청은 거부되며 실행 실패를 성공으로 간주하지 않는다. 실패 분기는 D07, D09 참조.

## LGT-D07. 집행 결과 및 오류 처리

![LGT-D07. 집행 결과 및 오류 처리](../diagrams/images/light/DIAGRAMS/07.png)

[Mermaid source](../diagrams/sources/light/DIAGRAMS/07.mmd)

Runtime의 격리 상태와 Docker의 실제 상태는 독립이다. Light는 Runtime 응답/명령 조회 결과를 기록하며 별도의 상시 대조 작업은 구현하지 않았다. Runtime이나 Docker 자체 장애에서는 보안 조치 성공을 보장할 수 없다.

## LGT-D08. ER 다이어그램 — 현재 light.db

![LGT-D08. ER 다이어그램 — 현재 light.db](../diagrams/images/light/DIAGRAMS/08.png)

[Mermaid source](../diagrams/sources/light/DIAGRAMS/08.mmd)

target_id, docker_id, command_id는 Runtime 데이터에 대한 논리 참조이며 DB 간 외래키가 아니다. scope/claim/result/payload는 JSON 문자열이고 시간은 Unix epoch 초다. claim은 GET /death-note 응답에서 제외된다. 정책 테이블은 현재 구현되지 않았다.

## LGT-D09. 상태 다이어그램 — 승인, 사건, 격리

### 조치 승인 상태 (Light의 실제 영속 값)

![조치 승인 상태 (Light의 실제 영속 값)](../diagrams/images/light/DIAGRAMS/09.png)

[Mermaid source](../diagrams/sources/light/DIAGRAMS/09.mmd)

APPROVED와 명령의 SUCCEEDED는 동일한 상태가 아니다. 명령 결과는 death_note.result에 별도 저장된다.

### 침해 사건 상태 (Light의 실제 영속 값)

![침해 사건 상태 (Light의 실제 영속 값)](../diagrams/images/light/DIAGRAMS/10.png)

[Mermaid source](../diagrams/sources/light/DIAGRAMS/10.mmd)

상태 전이는 현재 코드의 성공 조건 갱신을 나타낸다. 엄격한 사건 상태 머신 검증이나 CLOSED로 전이하는 API는 아직 없다.

### 격리 정책 (Runtime 권위 상태)

![격리 정책 (Runtime 권위 상태)](../diagrams/images/light/DIAGRAMS/11.png)

[Mermaid source](../diagrams/sources/light/DIAGRAMS/11.mmd)

격리 정책이 저장되어 있어도 물리 중지가 실패할 수 있다. Docker root나 외부 CLI가 이 애플리케이션의 정책을 우회할 수 있다.

## LGT-D10. Core 장애 중 독립 집행 — 검증된 시나리오

![LGT-D10. Core 장애 중 독립 집행 — 검증된 시나리오](../diagrams/images/light/DIAGRAMS/12.png)

[Mermaid source](../diagrams/sources/light/DIAGRAMS/12.mmd)

실제 CI의 일회용 Alpine 컨테이너 기반 시험을 표현한다. 실제 침입 탐지나 실제 Ringo/Misa 전체 그룹 격리 시험은 아니다. Runtime, Light, Docker가 정상 상태인 경우에만 Core 독립 집행이 성립한다.

## 추적성 및 검증

| 다이어그램 | 코드 / 시험 |
|---|---|
| D01–D04 | [compose.yaml](../../compose.yaml), [main.py](../../light/main.py), [service.py](../../light/service.py), [common.py](../../watari_common/common.py) |
| D05–D09 | [Light 구현](../../light/service.py), [Runtime 구현](../../runtime_controller/service.py), [test_runtime.py](../../tests/test_runtime.py), [test_integration.py](../../tests/test_integration.py) |
| D10 | [compose_smoke.py](../../tests/compose_smoke.py), [CI 49518549057](https://github.com/taegyu-heo-bigstar/watari/death-note/runs/49518549057) |

정책 엔진, 사건 종결, 자동 대응, 호스트 PID 제어는 현 구현 범위 밖이다. 문서 추가는 새 기능 구현 또는 신규 시험 수행을 의미하지 않는다.

## Rev. 3 — 보고 출처

현재 Light는 `ryuzaki_rule`, `ryuzaki_agent`만 새로운 보고자로 인증한다. 각각 `LIGHT_RYUZAKI_RULE_TOKEN`, `LIGHT_RYUZAKI_TOKEN`으로 구분한다. 기존 DB의 core/ryuzaki 보고 이력은 유지하되 기존 Core 보고 토큰은 더 이상 허용하지 않는다. Light의 독립 승인·집행과 DB 구조는 변경하지 않는다. [이전 안내](../REV3.md).

ERD(08)는 현재 스키마 v2의 `cases`, `reports`, `death_note`를 나타낸다. `cause_of_death`는 상징적 표시이며 `death_at`은 검증된 신규 종료에만 기록한다. [상세](DEATH_NOTE.md).
