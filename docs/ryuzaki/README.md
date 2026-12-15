# Ryuzaki — 서비스 설계 및 구현 현황

- 문서 ID: RYZ-IMPL-001
- 제품 버전: v0.0.1 Development Preview
- 작성일: 2026-12-15
- 기준: Rev. 3 역할 개편; 기존 기능의 시험 근거는 아래 참조.
- 성격: AS-IS 구현 문서. [SRS](../Watari_SRS_v0.0.1.md), [SDS](../Watari_SDS_v0.0.1.md)의 목표 설계와 구분한다.

## 1. 목적 및 경계

Ryuzaki는 Watari 프로젝트 내부의 읽기 전용 위협 조사 서비스다. 등록된 Ringo, Misa-Misa, Shinigami Eyes 컨테이너의 관측 데이터를 Kira Task Force로부터 얻어 조사하고, 의심 상황을 Light에 보고한다. Core에서 이전된 규칙 기반 감시와 Agent 기반 조사를 모두 담당한다. Ringo/Misa의 실제 영상·추론 데이터를 직접 처리하지 않는다.

- 실행 단위: 별도 Docker 컨테이너 `ryuzaki`, Python/FastAPI/Uvicorn (1 worker).
- 접근: 호스트 loopback `127.0.0.1:8102` → 컨테이너 8000. 내부 관리망으로 Runtime/Light와 통신.
- 자체 ryuzaki.db에 규칙 보고 큐를 저장한다. Agent 조사 상태는 메모리에 있고, 접수된 위협 보고는 Light에서 저장한다.
- Docker Socket, 호스트 PID·셸, 타 서비스 DB 변경, 격리·종료·연결 해제 권한 없음.

![1. 목적 및 경계](../diagrams/images/ryuzaki/README/01.png)

[Mermaid source](../diagrams/sources/ryuzaki/README/01.mmd)

## 2. 소스 구조

| 소스 | 책임 |
|---|---|
| [ryuzaki/main.py](../../ryuzaki/main.py) | 환경변수, Runtime/Light HTTP 클라이언트, lifespan 주기적 조사, 오류 로깅 |
| [ryuzaki/service.py](../../ryuzaki/service.py) | Investigator, LocalModelPlanner, FastAPI 라우트 |
| [watari_common/common.py](../../watari_common/common.py) | 인증, HTTP 클라이언트, ID 검증, 해시 |
| [runtime_controller/docker_adapter.py](../../runtime_controller/docker_adapter.py) | 컨테이너 관측 데이터 수집 (Runtime에서만 실행) |
| [compose.yaml](../../compose.yaml) | 배포, 네트워크 및 토큰 주입 |

## 3. 조사 흐름

1. 주기적 조사에서 등록 인스턴스 목록의 앞 20개 항목을 순차 처리하고, 격리된 항목을 건너뛴다. 한 사이클 종료 후 60초 대기한다. 정확히 60초마다 조사한다는 보장은 없다. 수동 API는 대상 ID를 직접 받는다.
2. Runtime의 GET /instances/{sid}로 실제 상태를 조회한다.
3. 최대 3번 Planner를 호출한다. observe는 GET /observations/{sid}, report는 보고 플래그 설정 후 루프 종료, finish는 루프 종료다. 허용되지 않은 행동은 HTTP 422 또는 모델 응답 검증 과정의 503으로 거절한다.
4. 최초 상태가 dead/restarting/unknown이거나 마지막 관측의 process_count가 50을 초과하면 이상으로 판단한다. 모델이 report를 선택했을 때도 보고한다. finish가 기존 이상 조건을 무효화하지 않는다.
5. 보고 심각도는 이상 조건 충족 시 medium, 모델 의심만 있을 때 low다. 증거와 불확실성을 문자열로 전달한다. 사건 판정 및 실제 조치는 Light와 관리자에게 맡긴다.

기본 Planner는 최초 상태가 running/unknown/restarting/dead일 때 관측을 한 번 요청하고 이후 종료한다. 따라서 기본 모드의 탐지 방식은 휴리스틱이며 AI 모델을 사용하지 않는다.

### 관측 가능 데이터

| 데이터 | 수집 방식 | 비고 |
|---|---|---|
| 실행/헬스 상태 | Docker inspect | 상태 조회 실패는 unknown |
| 네트워크 ID 목록 | Docker inspect | LLM 입력에는 제외 |
| 메모리 사용량 | Docker stats | 실행 중일 때 |
| 프로세스 개수 | Docker top | 실행 중일 때, 명령행·PID 목록 노출 안 함 |

패킷, 시스템 콜, 호스트 프로세스, CPU 시계열, 원시 로그 및 실제 침입 증거 수집은 현 구현에 없다. 프로세스 수 임계값은 고정값이며 서비스별 정상 기준선이 아니다.

## 4. 선택적 LLM

LocalModelPlanner는 운영자가 명시적으로 지정한 Ollama 호환 HTTP 서버의 /api/generate를 호출한다. 모델 ID에 기본값이 없으며 서버와 모델은 Watari Compose에서 자동 배포하지 않는다.

- 입력: 상태/헬스와 제한된 구조화 관측 데이터 (status, health, process_count, memory_bytes).
- 출력: 정확히 하나의 action 키를 가진 JSON; observe/report/finish 중 하나만 허용.
- 모델 요청 timeout 5초, temperature 0, num_predict 64, stream false.
- 허용 호스트: 코드에서 private/loopback IP로 판정되거나 ollama, localhost, host.docker.internal인 이름. HTTP만 허용, redirect 및 환경 프록시 비활성. DNS 이름 허용 자체가 망 격리를 보장하지 않으므로 신뢰된 로컬 네트워크를 별도로 구성해야 한다. localhost는 Ryuzaki 자신의 컨테이너를 가리킨다.
- 외부 제공자 자동 호출·자격증명 전송·원시 로그 전송 없음. 모델 출력 자체는 신뢰하지 않는다.
- 모델 장애/잘못된 응답 시 503. 자동 휴리스틱 fallback은 없다.

모델은 행동을 선택할 뿐 자체적으로 도구를 실행하거나 대응 명령을 생성하지 못한다.

## 5. 보안과 실패 처리

Runtime 읽기 토큰, Light 보고 토큰, Ryuzaki 관리자 토큰은 목적별로 독립 관리한다. 이상은 침입 확정이 아니며 운영 장애도 포함될 수 있다. event_id는 ryuzaki, Docker ID, 초기 상태 및 5분 시간 버킷의 해시다. 같은 ID에서 증거 내용이 달라지면 Light가 409를 반환할 수 있다.

주기적 조사 오류는 로깅하고 다음 대상을 진행한다. Agent 보고 전송 실패 시 영속 재시도 큐는 없다. 규칙 보고는 자체 DB에 저장하여 재시도한다. 격리 대상 제외 정책은 자동 조사에만 적용된다. 건강 상태 API는 플래너 종류를 표시하지만 실제 LLM/Runtime 연결을 확인하는 readiness probe는 아니다.

## 6. 검증 및 한계

| 항목 | 상태 |
|---|---|
| 허용 외 모델 행동 거부, 비밀 필드 제외 | 모의 HTTP 시험 통과 |
| 모델의 report 응답 처리, 공개 HTTPS URL 거부 | 모의/단위 시험 통과 |
| Ryuzaki 규칙 보고와 Agent 보고의 Light 사건 통합 | 모의 API 통합 시험 통과 |
| 실제 Docker Compose의 Ryuzaki 서비스 실행 | smoke test의 health 확인 |
| 실제 로컬 모델 추론, 정상 기준선 기반 분석, 실제 공격 탐지 | 미검증 또는 미구현 |
| 복수 관측 도구 선택, 사건 연계 장기 기억, Agent 지속 보고 큐 | 미구현 |

근거: [test_agent.py](../../tests/test_agent.py), [test_integration.py](../../tests/test_integration.py), [compose_smoke.py](../../tests/compose_smoke.py), [CI 실행 49518549057](https://github.com/taegyu-heo-bigstar/watari/death-note/runs/49518549057). CI 성공이 모든 SRS 요구사항 충족 또는 침입 탐지 정확도를 의미하지 않는다.

## 7. 향후 보완 (미구현)

서비스별 정상 기준선, 시계열과 다종 읽기 도구, 보고 중복/재전송 관리, 지속 가능한 조사 이력, 실제 LLM 및 탐지 정확도 평가, 개인정보 최소 전송 검증. 사용자 승인 없는 집행 권한은 부여하지 않는다.

[API 및 환경변수](API.md) · [Light 문서](../light/README.md) · [전체 구현 현황](../IMPLEMENTATION.md)

[기능 및 구조 다이어그램](DIAGRAMS.md)

## Rev. 3 — 규칙 기반 탐지 추가

RuleDetector (`ryuzaki/rules.py`)는 전체 등록 목록에서 격리 대상 제외 후 dead/restarting/unknown을 탐지한다. 모델이나 Agent를 호출하지 않는다. 규칙 루프는 완료 후 30초 대기, Agent 루프는 완료 후 60초 대기한다. `POST /monitor/poll`은 8102에서 Ryuzaki 관리자 토큰으로 실행한다. 동시 규칙 검사 시 409. 규칙 보고는 `ryuzaki.db`의 pending_reports에 저장하고 `LIGHT_RYUZAKI_RULE_TOKEN`으로 전달한다. Agent는 기존 `LIGHT_RYUZAKI_TOKEN`을 사용한다. 규칙 큐는 전송 실패 후 재시도하고 재시작에도 유지된다. Agent 큐는 여전히 휘발성이다. 두 루프 모두 Core와 독립이나 Ryuzaki 서비스 자체 중단 시 모두 중단된다. [이전 안내](../REV3.md).
