# Light — 서비스 설계 및 구현 현황

[선택적 LLM 권고와 보안 검토함](../LLM-AND-REVIEWS.ko.md) · 검토 결과는 참고용이며 집행 권한이 없다.

> [선택 실행](../OPTIONAL-SERVICES.ko.md)에서 확인집행은 Mikami가 담당한다. 아래 직접 승인 절차는 기존 4개 구성에만 적용된다. [집행 분리 모드](../GOVERNANCE.ko.md)에서는 Mikami가 승인과 실행을 담당한다.

[기능·요구사항·화면과 상세 설계](SPEC.md) · [전체 문서](../README.md)

- 문서 ID: LGT-IMPL-001
- 제품 버전: v0.0.1 Development Preview
- 작성일: 2026-12-15
- 기준: Rev. 3 역할 개편; 기존 기능의 시험 근거는 아래 참조.
- 성격: AS-IS 구현 문서. [SRS](../Watari_SRS_v0.0.1.md), [SDS](../Watari_SDS_v0.0.1.md)의 목표 설계와 구분한다.

## 1. 목적 및 경계

Light는 Watari 내부의 침해 사고 대응 서비스다. Ryuzaki의 규칙 감시와 Agent 조사 보고를 접수하고 사건을 통합하며, 관리자 승인에 묶인 보안 조치를 Kira Task Force에 직접 요청한다. 일반 운영 제어는 Core, 위협 조사와 보고는 Ryuzaki, Docker 명령의 실제 실행 및 격리 권위 상태는 Runtime이 담당한다.

- 별도 Docker 컨테이너 `light`, Python/FastAPI/Uvicorn (1 worker).
- 호스트 loopback 127.0.0.1:8101 → 컨테이너 8000.
- 자체 SQLite `/data/light.db`, Compose named volume light-db.
- Docker Socket 직접 접근 없음. Runtime 보안 API 권한만 소유한다.
- Core 없이 보안 집행 가능 (Light, Runtime, Docker, 영속 데이터 및 관리자 접속 경로 정상 전제).

![1. 목적 및 경계](../diagrams/images/light/README/01.png)

[Mermaid source](../diagrams/sources/light/README/01.mmd)

## 2. 소스 구조

| 소스 | 책임 |
|---|---|
| [light/main.py](../../light/main.py) | 환경변수, Runtime 클라이언트, 토큰/서명 키, 앱 초기화 |
| [light/service.py](../../light/service.py) | 보고 검증, 사건/조치 관리, 승인·반려·집행 API, SQLite |
| [runtime_controller/service.py](../../runtime_controller/service.py) | 권한과 서명 검증, 격리 정책, 실제 집행 원장, 명령 충돌 조정 |
| [runtime_controller/docker_adapter.py](../../runtime_controller/docker_adapter.py) | Docker 명령 실행 및 상태 확인 |
| [watari_common/common.py](../../watari_common/common.py) | DB, 인증, 서명, HTTP |

## 3. 위협 접수 및 사건 관리

Ryuzaki 규칙/Agent 별도 보고 토큰으로 출처를 식별한다. 보고 스키마는 event_id, target_id, docker_id, severity, evidence, uncertainty다. Runtime에 등록된 대상과 Docker ID 일치를 확인하고, 증거와 불확실성 문자열을 마스킹한 후 저장한다. 동일 event_id와 동일 원본 지문은 기존 사건을 반환하고, 상이한 지문이면 409다. 같은 논리 ID와 Docker ID의 미종결 사건에 보고를 합친다.

현재 자동 조치 제안 엔진은 없다. 관리자가 사건에 대응 조치를 제안하고, 범위와 의존 서비스 목록을 확인하고, 명시적으로 승인한 다음 별도 집행 API를 호출한다.

## 4. 보안 조치

| operation | 동작 | 범위 |
|---|---|---|
| quarantine | Runtime에 격리 및 컨테이너 중지 요청 | 등록 대상 단일 컨테이너, 네트워크 목록은 비어야 함 |
| disconnect | 격리·중지 후 명시적으로 승인된 Docker 네트워크 해제 | 등록 대상 및 격리용 라벨을 가진 네트워크 |
| release | 복구 사유 제출 및 승인 후 격리 해제, 필요한 네트워크 복구 | 기존 격리 범위; 자동 시작 없음 |

일반 운영의 연결 설정 해제와 보안상 Docker 네트워크 분리는 다른 기능이다. 임의의 호스트 프로세스 종료, 방화벽 조작, 컨테이너 삭제, 전체 Compose 그룹 격리는 지원하지 않는다. 등록된 Ringo gateway 중지는 전체 Ringo 그룹 중지와 동일하지 않다.

승인 증표는 HMAC-SHA256 기반의 공유 키로 서명한다. action_id, command_id, 대상 ID/Docker ID/registry_version, operation, networks, approver, approved_at, expires_at, affected를 포함한다. 승인 유효기간은 정책에 따라 1~300초이며 기본값은 300초다. Runtime은 별도 서비스 토큰과 서명·만료·대상·범위를 검사한다. 동일 명령의 재호출은 Runtime 원장의 기존 결과를 반환하며, 승인되지 않은 조치는 실행할 수 없다.

Runtime은 열린 격리 상태를 먼저 기록하고 일반 운영의 재실행을 차단한다. 물리적 중지 실패 시 격리 정책 유지와 실제 상태 확인을 구분한다. Docker 접근 권한을 가진 외부 운영자나 호스트 root는 이 애플리케이션 정책을 우회할 수 있다.

## 5. 사건·승인 DB (스키마 v3 핵심 7개 테이블)

추가 테이블은 security_reviews와 recommendations다. 모델 설정 시 llm_usage에 예약한 호출량을 기록한다. 분리 모드에서는 review_context와 automatic_decisions도 사용한다.

[현재 ERD](DIAGRAMS.md) · [저장 및 이전 정책](DEATH_NOTE.md)

scope, claim, result, payload는 JSON 문자열. 시간 필드는 Unix epoch 초. 승인 상태는 PENDING, APPROVED, REJECTED다. 사건은 OPEN으로 생성되고 성공한 격리/차단은 CONTAINED, 성공한 해제는 RECOVERY_REVIEW로 전이한다. 복구 검토 후 관리자가 종결하면 CLOSED가 된다. 정책 버전과 조치별 스냅샷, 종결 사유, 결정 감사는 별도 테이블에 저장한다. 만료가 EXPIRED로 자동 전이하지는 않는다.

실제 격리 상태와 물리적 명령 결과의 권위 저장소는 runtime.db이고 Light는 조치와 반환 결과를 기록한다. GET /death-note/{aid}는 내부 claim 필드를 제외한다.

## 6. 실패 및 권한 모델

- 승인 없는 집행은 409; 대상이 변경되거나 범위가 부적합하면 거부.
- Runtime 요청 503이면 동일 command_id 조회를 시도하며 확인할 수 없으면 집행 미확인으로 응답한다.
- Core 장애는 Light의 승인 및 Runtime 집행 자체를 막지 않는다. Runtime/Docker/Light/DB 장애 시 독립 집행을 보장하지 않는다.
- /health는 단순 앱 상태이며 Runtime readiness를 보장하지 않는다.
- 관리자 API 토큰 또는 독립 웹 세션을 사용한다. /ui에서 승인과 집행을 분리하며, 다중 승인과 자율집행은 지원하지 않는다.

## 7. 시험 현황

| 검증 | 상태 |
|---|---|
| Ryuzaki 규칙/Agent 보고 동일 사건 통합 | 모의 API 통합 시험 통과 |
| 승인 전 집행 거부 및 승인 후 격리 | 모의 API 통합 시험 통과 |
| 실제 Docker 격리, 일반 시작 거부 | 실제 Docker 단일 대상 시험 통과 |
| 4개 서비스 실행 후 Core 중단, Light 독립 승인/집행, Core 재실행 후 일반 시작 차단 | 실제 Compose smoke 시험 통과 |
| 네트워크 격리/해제, 서명 거부, 명령 멱등 및 장애 보존 | Runtime 모의 시험 통과 |
| 실제 Ringo/Misa 종단 간 위협 탐지·격리, 완전한 정책/복구 시험 | 미검증 또는 미구현 |

근거: [test_integration.py](../../tests/test_integration.py), [test_runtime.py](../../tests/test_runtime.py), [test_docker_integration.py](../../tests/test_docker_integration.py), [compose_smoke.py](../../tests/compose_smoke.py), [CI 실행 49518549057](https://github.com/taegyu-heo-bigstar/watari/actions/runs/49518549057). 실제 Compose 시험의 대상은 일회용 Alpine 컨테이너이며 위협 보고는 시험 입력이었다. 실제 공격을 탐지하거나 차단했다는 의미는 아니다.

## 8. 향후 보완 (미구현)

지속적인 상태 대조와 실제 서비스 그룹 단위 대응은 후속 과제다. 자동 처단은 별도 정책·검증·사용자 승인 범위를 정의하기 전까지 구현하지 않는다.

[API 및 설정](API.md) · [Ryuzaki 문서](../ryuzaki/README.md) · [전체 구현 현황](../IMPLEMENTATION.md)

[기능 및 구조 다이어그램](DIAGRAMS.md)
