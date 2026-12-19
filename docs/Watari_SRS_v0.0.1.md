# Watari — Software Requirements Specification

> [현행 기본 구성](OPTIONAL-SERVICES.ko.md) · 신규 설치는 Core와 Kira Task Force만 실행해야 한다. 네 스위치의 16가지 조합 중 선행 조건을 만족하는 6개만 적용해야 한다. Mikami 부재 시 확인집행을, Matsuda 부재 시 자율 관측을 거부해야 한다. 아래 고정 배치와 직접 승인 흐름은 기존 구성에 해당한다.

> [집행 권한 분리 모드](GOVERNANCE.ko.md)에서 제공하는 기능과 실행 절차를 확인한다. 아래 명세에는 목표 설계가 포함된다.

| 항목 | 값 |
|---|---|
| 문서 ID | WATARI-SRS-001 |
| 제품 버전 | 0.0.1 (MVP) |
| 문서 개정 | Rev. 3 + 단일 호스트 설계 보완 |
| 작성일 | 2026-12-15 |
| 상태 | 기존 목표 명세와 후속 설계. [현행 동작](IMPLEMENTATION.md) · [집행 분리](SINGLE-HOST.ko.md) |

## 1. 개요

기능정의서 Rev. 3의 규범 명세. MUST는 필수, SHOULD는 권고, TBD는 미확정이다. 제품은 단일 Linux Docker 호스트에서 사전 생성한 Ringo/Misa-Misa/Eyes를 관리한다. Core, Ryuzaki, Light, Kira Task Force는 별도 서비스이고 Controller만 Docker Socket을 소유한다. P0는 운영 기반, P1은 보안·분석 확장이다.


![1. 개요](diagrams/images/Watari_SRS_v0.0.1/01.png)

[Mermaid source](diagrams/sources/Watari_SRS_v0.0.1/01.mmd)

## 2. 기능 요구사항

| ID | 단계 | MUST / 검증 기준 |
|---|---|---|
| FR-INS-001 | P0 | Core는 Controller를 통해 허용된 논리 ID/Docker ID를 등록; 중복/미확인 거부 |
| FR-INS-002 | P0 | 등록만 해제; 활성/비활성 의존 관계 또는 열린 격리 시 거부 |
| FR-INS-003 | P0 | 일반 시작은 격리·필수 연결·의존성 검사 후 실행; 이미 실행 중 멱등 |
| FR-INS-004 | P0 | 일반 중지; 활성/미확인 소비자 Eyes 거부 |
| FR-INS-005 | P0 | 일반 재시작; 동일 정책 및 실제 상태 확인 |
| FR-INS-006 | P0 | 등록/실행/헬스/시각을 구분해 조회 |
| FR-INS-007 | P0 | Core 및 Controller 복구 시 등록·실제 상태 대조; 자동 재시작 금지 |
| FR-INS-008 | P1 | CPU/RAM 수집 실패 UNKNOWN |
| FR-INS-009 | P1 | 최근 로그 조회 범위 및 비밀값 제한 |
| FR-CON-001 | P0 | Misa별 Ringo 또는 외부 영상 주소 관리 |
| FR-CON-002 | P0 | Misa별 Eyes 하나 지정; 복수 Misa 공유 가능 |
| FR-CON-003 | P0 | Controller를 통한 설정 변경/재시작/실제 검증; 실패 복원 시도 |
| FR-CON-004 | P0 | 목표 연결과 마지막 검증 연결 구별, 활성 소비자 조회 |
| FR-CON-005 | P0 | Eyes 헬스/모델/큐 지표 조회 |
| FR-CON-006 | P0 | 격리·미호환 신규 연결 금지 |
| FR-CON-007 | P0 | 선택 Misa 중지 확인 후 설정 해제, 타 소비자 유지, 필수 미할당 시작 거부 |
| FR-DAT-001 | P0 | 등록·연결 권위 데이터는 Controller에 유지, Core는 API 사용 |
| FR-DAT-002 | P0 | Core 모델 메타데이터 등록/조회, 승인 경로 RO 공유 |
| FR-DAT-003 | P1 | 선택 분석 이벤트 멱등 저장 |
| FR-DAT-004 | P0 | 실행 감사는 Controller, 데이터 감사는 Core; 통합 조회 |
| FR-DAT-005 | P1 | Light 승인/사건과 Controller 격리/집행의 영속 기록 조회; Core 장애에 의존하지 않음 |
| FR-DAT-006 | P1 | DB별 일관 백업·시험 복원 및 참조/격리 대조 |
| FR-DAT-007 | P1 | 확인된 범위/건수의 분석 메타데이터 삭제와 감사 원자 처리, 운영/보안 이력 보존 |
| FR-MON-001 | P1 | Ryuzaki의 inspect/stats/top/events 제한 관측; 실패는 미확인 |
| FR-MON-002 | P1 | 승인 로그 수집/마스킹 |
| FR-MON-003 | P1 | 정적 규칙 결과 Light 전달, 중복 억제; Agent/LLM 장애와 독립 |
| FR-RYZ-004 | P1 | 출처/관측 ID/시각/대상/심각도/확신도/근거/불확실성/제안 보고 |
| FR-RYZ-005 | P1 | Light 직접 인증 보고 및 제한 재시도 |
| FR-RYZ-006 | P1 | 주기/이벤트 기반 동적 읽기 도구 선택, Core 장애 시 Controller의 허용 관측 사용 |
| FR-RYZ-007 | P1 | 셸·Socket·타 서비스 DB 쓰기·승인·종료·삭제 금지 (자체 보고 큐 쓰기 허용); 프롬프트 주입 방어, 예산 제한, 외부 전송 기본 금지 |
| FR-LGT-001 | P1 | 인증·스키마·대상·중복 검증; 관련 보고를 사건으로 묶음 |
| FR-LGT-002 | P1 | 별도 관리자 승인/반려 API 및 최소 UI; 조치, 대상, 영향 범위 표시; Core 의존 금지 |
| FR-LGT-003 | P1 | 승인된 격리·중지를 Controller로 직접 요청, 결과 독립 조회 |
| FR-LGT-004 | P1 | 격리 정책과 실제 Docker 상태 분리 |
| FR-LGT-005 | P1 | 원인 제거 확인 및 승인된 해제, 자동 시작 금지 |
| FR-LGT-006 | P1 | Light가 사건·정책·승인·결과·명령 ID 기록 |
| FR-LGT-007 | P1 | 승인된 보안 차단은 격리·중지 및 허용 네트워크 분리; 실제 상태 검증 및 실패 표시 |
| FR-LGT-008 | P1 | 사건 통합·정책 버전·대응 상태·복구 검토 관리 |
| FR-RTC-001 | P0 | Controller는 독립 서비스로만 Socket을 소유; 다른 서비스의 직접 접근 금지 |
| FR-RTC-002 | P0 | Core 운영 권한·Light 보안 권한·Ryuzaki 제한 읽기를 서로 다른 인증 주체로 강제; 기본 거부 |
| FR-RTC-003 | P0 | 등록, 연결, 설정 파일의 허용 범위, 실제 실행 기록을 Controller가 단독 소유 |
| FR-RTC-004 | P1 | 격리 정책을 먼저 영속화하고 이후 물리 조치; 일반 운영 명령에서 재검증; 실패 시 격리 유지 |
| FR-RTC-005 | P0/P1 | 동일 명령 ID/지문 재요청 멱등; 다른 내용 충돌 거부; 변경 직렬화 및 장애 후 대조 |
| FR-RTC-006 | P1 | Core 중단 중 기존/신규로 접수된 유효 사건에 대한 Light 직접 승인·집행·결과 조회 성공; Controller·Light·Docker 정상 전제 |

기존 FR-INS/CON/DAT는 동일 suffix WAT-INS/CON/DAT에 대응. FR-MON-003→WAT-DET-001, FR-RYZ-004~007→RYZ-EVT-001/002, RYZ-AGT-001/002, FR-LGT-001~008→LGT-EVT-001, POL-001, ACT-001/002/003, AUD-001, ACT-004, INC-001, FR-RTC-001~006→RTC-001~005(권한 및 저장 세분화).

## 3. 연동 요구사항

| ID | MUST |
|---|---|
| IR-001 | Ringo 독립 영상 제공 |
| IR-002 | Misa 독립 실행, 영상/Eyes URL 외부 설정 |
| IR-003 | 한 Misa = 영상 입력 하나·Eyes 하나, 추적 상태 독립 |
| IR-004 | Eyes별 모델 실행 객체 1개(모델별), 초기 단일 워커; 여러 클라이언트 |
| IR-005 | bounded FIFO, request ID, 만료/포화 오류; 실행 전 만료 폐기, 이미 실행 중 취소 미보장 |
| IR-006 | 헬스, 큐 용량/깊이, 모델 ID/버전 |
| IR-007 | 유한 대기·재시도 및 낡은 프레임 제거 |
| IR-008 | 독립/관리 동일 이미지 |
| IR-009 | 분석 결과 전송 선택, Core 중단 시 분석 루프 비차단 |
| IR-010 | Light↔Controller 인증 API 직접 통신, Core 미경유 |
| IR-011 | 별도 관리자 인증 승인 경로; 승인 대상과 조치 및 만료 고정 |

REST 논리 경로는 SDS에 정의한다. 영상·추론 트래픽은 관리 서비스에 경유하지 않는다. 큐 시험값 16/1 inflight/500ms 대기, 목표 FPS/지연/최대 처리량 TBD.

## 4. 데이터 및 상태

DR-001 등록, DR-002 연결/설정 적용 상태, DR-003 모델 메타데이터, DR-004 감사, DR-005 분석 이벤트, DR-006 위협 보고, DR-007 보안 조치/격리, DR-008 사건/정책, DR-009 Controller 실행 원장, DR-010 Ryuzaki 규칙 보고 큐. 상세 ERD 참조. DB 4개는 각각 단독 소유하며 공유 직접 쓰기 금지; 서비스 간 ID/스냅샷을 API로 검증한다.

상태: 등록 REGISTERED/MISSING/UNREGISTERED; Docker CREATED/RUNNING/EXITED/RESTARTING/DEAD/UNKNOWN; 헬스 HEALTHY/DEGRADED/UNREACHABLE/UNKNOWN; 연결 PENDING/APPLIED/FAILED/UNVERIFIED/DISCONNECTED; 정책 NORMAL/QUARANTINED; 승인 PENDING/APPROVED/REJECTED/EXPIRED; 실행 ACCEPTED/RUNNING/SUCCEEDED/FAILED/UNKNOWN. 격리 정책과 물리 상태는 독립. 복구 후 자동 시작 금지.

## 5. 비기능 요구사항

| ID | 기준 |
|---|---|
| NFR-001 | 영상/추론의 관리 독립성, Light 집행의 Core 독립성 |
| NFR-002 | 2개 이상 Misa/Eyes 설정 확장 |
| NFR-003 | Controller만 Socket; 역할별 API 최소 권한, 임의 프록시/셸 금지 |
| NFR-004 | 승인 사설망·인증·CSRF 방어·비밀 미커밋 |
| NFR-005 | DB별 상태/감사 영속, 큐 휘발 허용 |
| NFR-006 | 유한 시간/재시도, 실패와 UNKNOWN 표시 |
| NFR-007 | 정적 CPU/RAM/장치; 자동 GPU 스케줄링 제외 |
| NFR-008 | 네 서비스 독립 이미지, 계약 기반 연동 |
| NFR-009 | 허용 경로, 모델 RO, 민감 정보 보호 |
| NFR-010 | Controller 단일 실행 직렬화, 보안 우선·격리 우회 방지 |
| NFR-011 | 공유/개별 추론 실측, 수치 SLA TBD |
| NFR-012 | Controller/DB 장애 시 변경 명령 fail-closed; 복구 시 대조, Core 장애가 승인/집행을 막지 않음 |

## 6. 인수 시험 계획 (전체 인증 전)

| ID | 검증 결과 조건 |
|---|---|
| AT-01 | Ringo 및 Misa+Eyes 독립 실행 |
| AT-02 | 등록·일반 제어, 미등록/비인가/활성 Eyes 중지 거부 |
| AT-03 | 두 Misa 공유 모델 결과 및 객체 1개 계측 |
| AT-04 | 수동 Eyes 재할당, 타 파이프라인 유지 |
| AT-05 | 큐 포화/만료 유한 |
| AT-06 | Core 중지에도 기존 영상 유지, 등록 복원 |
| AT-07 | 설정 변경 실패 및 복원 시도 |
| AT-08 | 정적/Agent 보고 인증, 반려 시 집행 없음 |
| AT-09 | 격리·중지 검증, 일반 시작 금지, 승인 해제 후 별도 시작 |
| AT-10 | Controller/Docker 장애·중지 실패 미성공, 열린 격리 유지 |
| AT-11 | DB 소유자별 재시작 후 기록 유지 |
| AT-12 | 공유 모델 RO, 허용 외 경로 거부 |
| AT-13 | 분석 이벤트 중복 방지·백업 복원 |
| AT-14 | CPU/RAM/로그/Eyes 지표 및 실패 표시 |
| AT-15 | Socket 단독 마운트, 역할별 비인가 호출 거부 |
| AT-16 | 공유·개별 추론 처리량/지연/메모리 비교 |
| AT-17 | 운영 연결 해제 및 필수 미할당 시작 거부 |
| AT-18 | 규칙 결과 재현, Agent/LLM 장애 및 Core 중지에도 Ryuzaki 규칙 감시 지속 |
| AT-19 | 동적 도구, 근거 보고, 예산 및 악성 로그 지시 거부 |
| AT-20 | 중복 보고/승인 억제, 미승인 무집행 |
| AT-21 | 분석 삭제 범위/롤백/감사·보안 보존 |
| AT-22 | Core만 중지, Light 독립 로그인·승인→Controller 격리·종료·기록·조회 성공 |
| AT-23 | Core 보안 API, Light 일반 시작, Ryuzaki 변경 API 및 임의 대상 거부 |
| AT-24 | 일반 시작/재시작/설정 변경과 격리 경쟁; 격리 커밋 이후 재시작/우회 거부; ID 교체 거부 |
| AT-25 | Controller 중단/DB 쓰기 실패/응답 유실; fail-closed, 복구 대조 및 멱등 |
| AT-26 | 승인된 전용 Docker 네트워크만 차단, 대상 및 영향 확인, 해제 후 운영 복구 별도 |

## 7. 범위와 위험

MVP는 등록된 컨테이너 수준 대응만 허용한다. 개별 호스트 PID 종료, 호스트 전체 네트워크 차단, 자율 AI 집행, 컨테이너 생성/삭제, 감사 삭제 제외. Controller는 공통 장애 지점이며 호스트 root/외부 Docker CLI까지 강제 통제하지 못한다. 전체 Compose 중지와 Core 단독 장애는 구별한다. 인증 구체 방식·Agent 모델·호스트 자원·실제 연동 호환성은 TBD/미검증.

## 기술 근거

- Docker daemon 접근 보호: https://docs.docker.com/engine/security/protect-access/
- Docker 권한 제어: https://docs.docker.com/engine/extend/plugins_authorization/
- Docker SDK: https://docker-py.readthedocs.io/en/stable/containers.html
- Docker 네트워크: https://docs.docker.com/engine/network/
- SQLite FK: https://www.sqlite.org/foreignkeys.html
- NIST SP 800-61r3: https://csrc.nist.gov/pubs/sp/800/61/r3/final (탐지·대응·복구 책임 분리의 참고, 준수 인증 아님)
- OWASP Agentic AI: https://genai.owasp.org/ (에이전트 최소 권한 참고)


## Development addendum — VMC-001

Version observations shall distinguish registry generation, product version, Git revision, image ID and declared contracts. Evidence-free compatibility remains UNKNOWN. Core and Light administer independent sessions; no automatic replay/release. See [version contract](VERSIONING.md) and [implementation / remaining acceptance](OPERATIONS-AND-ACCEPTANCE.md).

## 권한 분리 인수 시험 · 계획

| ID | 요구사항 | 시험과 기대 결과 |
|---|---|---|
| AT-27 | WF-01 · 증거 출처 보존 | 동일 원천의 두 보고를 한 사건에 연결하고 감독 근거는 한 개로 계산한다. |
| AT-28 | WF-02 · 최소 권한 | 미승인 범위와 감독 불명 상태에서 Light 신규 집행이 모두 차단돼야 한다. |
| AT-29 | WF-03 · 건별 승인 | 공유 Eyes에 연결된 소비자를 교체한다. 변경 전 승인으로 실행할 수 없어야 한다. [MK-R01~08](mikami/SRS.md) |
| AT-30 | WF-04 · 보수적 감독 | 정상 점검, 모델 단독 판단, 관측 지연에서 최종 정지 요청 0회. [MT-R01~08](matsuda/SRS.md) |
| AT-31 | WF-05 · 경합과 재시작 | 같은 조치의 동시 접수는 최대 1회, 이전 세대 요청의 자동 재개는 0회다. |
| AT-32 | 미디어 연속성 | 두 Misa의 실제 수신 프레임을 별도로 기록하고 Core 중단과 권한 변경만으로 미디어가 중단되지 않는지 확인한다. |

시험 보고서에는 대상 Docker ID, 이미지와 정책 버전, 관측 시각, 명령 ID, 기대값과 실제값을 남긴다. 실제 영상, 비밀 키와 인증 헤더는 제외한다.
