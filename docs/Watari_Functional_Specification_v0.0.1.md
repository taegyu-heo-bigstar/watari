# Watari — 기능정의서

> [현행 기본 구성](OPTIONAL-SERVICES.ko.md) · 필수 두 서비스로 영상 관리를 제공한다. 관리자는 의존 역할과 중지 영향을 확인한 후 네 보안 서비스를 선택 실행한다. Ryuzaki 단독 실행 시 보고는 로컬에 보존한다. 아래 고정 배치와 직접 승인 흐름은 기존 구성에 해당한다.

> [집행 권한 분리 모드](GOVERNANCE.ko.md)에서 제공하는 기능과 실행 절차를 확인한다. 아래 명세에는 목표 설계가 포함된다.

| 항목 | 값 |
|---|---|
| 문서 ID | WATARI-FS-001 |
| 제품 버전 | 0.0.1 (MVP) |
| 문서 개정 | Rev. 3 + 단일 호스트 설계 보완 |
| 작성일 | 2026-12-15 |
| 상태 | 기존 목표 명세와 후속 설계. [현행 동작](IMPLEMENTATION.md) · [집행 분리](SINGLE-HOST.ko.md) |

## 1. 목적·범위

Rev. 1의 관리·감시·Agent 탐지·분석 데이터 삭제 요구를 계승하고, Light 집행의 Core 의존성을 제거한다. 단일 Linux Docker 호스트, 사전 생성 컨테이너, Docker Compose, 3개 프로젝트(ringo, misa, watari)를 유지한다. Watari 내부 실행 단위는 watari-core, kira-task-force, ryuzaki, light 네 종류, 전체 서비스 유형은 일곱 종류이다. 제품 버전은 유지한다. 본 문서는 Rev. 2를 대체하는 통합 개정본이다.


![1. 목적·범위](diagrams/images/Watari_Functional_Specification_v0.0.1/01.png)

[Mermaid source](diagrams/sources/Watari_Functional_Specification_v0.0.1/01.mmd)

## 2. 책임과 권한

| 주체 | 책임 | 금지 |
|---|---|---|
| Core | 정상 운영·연결 관리, 공유 모델/분석 메타데이터 | 보안 집행·해제 권한, 직접 Docker Socket |
| Ryuzaki | 정적 규칙 탐지 및 동적 추가 관측·가설 검증·근거 보고 | 제어·삭제·승인·셸 |
| Light | 위협 검증·사건 통합·정책·관리자 승인·격리/종료 요청·검증·복구 | 일반 시작/재시작, 임의 Docker API |
| Kira Task Force | 등록/연결/격리 및 실행 기록의 권위 저장, 인가·충돌 조정·실행·확인 | 임의 명령 프록시, 이미지/컨테이너 생성·삭제 |

Light는 Core와 무관한 자격증명 및 독립 승인 경로로 Controller에 접근한다. Controller는 양쪽의 명령을 구별하며 보안 격리가 일반 운영보다 우선한다. 물리 실행은 Controller, 보안 집행 결정과 요청의 소유권은 Light이다.

## 3. 기능과 수용 기준

| ID | 단계 | 기능 및 수용 기준 |
|---|---|---|
| WAT-INS-001 | P0 | 사전 생성·허용된 대상 등록; 정확한 Docker ID/라벨 확인, 중복 거부 |
| WAT-INS-002 | P0 | 등록 해제만 수행; 연결 또는 열린 격리 존재 시 거부, 컨테이너·감사 보존 |
| WAT-INS-003 | P0 | 시작; 필수 연결·의존 서비스·격리 검사, 이미 실행 중이면 멱등 |
| WAT-INS-004 | P0 | 정상 중지; 활성 또는 미확인 Eyes 소비자가 있으면 거부 |
| WAT-INS-005 | P0 | 재시작; 동일 의존/격리 제한, 실행 및 헬스 검증 |
| WAT-INS-006 | P0 | 등록·Docker·헬스·확인 시각 구분; 실패는 UNKNOWN |
| WAT-INS-007 | P0 | Core와 Controller 각각 재시작 후 대조; 자동 시작 없음 |
| WAT-INS-008 | P1 | CPU/RAM 통계, 수집 실패는 0 아님 |
| WAT-INS-009 | P1 | 제한된 최근 로그 및 비밀값 마스킹 |
| WAT-CON-001 | P0 | Misa별 단일 Ringo 또는 외부 호환 영상 URL |
| WAT-CON-002 | P0 | Misa별 Eyes 하나 수동 할당, 여러 Misa 공유 |
| WAT-CON-003 | P0 | 호환성 확인, Controller의 승인 경로 설정 교체, 해당 Misa만 재시작; 실패 복원 시도 |
| WAT-CON-004 | P0 | 목표/검증 연결과 소비자 목록 구분 |
| WAT-CON-005 | P0 | Eyes 헬스, 모델 ID/버전, 큐 깊이/용량 조회 |
| WAT-CON-006 | P0 | 격리·미호환 대상 할당 거부 |
| WAT-CON-007 | P0 | 운영 연결 해제: 해당 Misa 중지 검증→선택된 연결 설정 해제→검증; 필수 미할당 시 시작 불가 |
| WAT-DAT-001 | P0 | 등록·연결 정보는 Controller API로 관리·조회, 재시작 시 유지 |
| WAT-DAT-002 | P0 | 모델 ID/버전/허용 경로/해시 메타데이터; 파일 RO 마운트 |
| WAT-DAT-003 | P1 | 선택적 분석 이벤트 저장·조회, ID 멱등 |
| WAT-DAT-004 | P0 | Controller 실행 감사와 Core 데이터 감사 조회; 성공/실패/거부 구분 |
| WAT-DAT-005 | P1 | Light 사건/승인 및 Controller 격리/집행 기록 통합 조회 |
| WAT-DAT-006 | P1 | 각 DB 일관 백업, 통제된 복원 및 교차 대조 |
| WAT-DAT-007 | P1 | 관리자 확인 후 분석 메타데이터 선택/전체 삭제; 건수 확인, 트랜잭션 및 감사; 보안 기록 보존 |
| WAT-MON-001 | P1 | Ryuzaki의 Controller 읽기 API로 inspect/stats/top/events 감시; 유한 주기·재연결 대조 |
| WAT-MON-002 | P1 | Ryuzaki의 제한 로그 수집/마스킹 |
| WAT-DET-001 | P1 | Ryuzaki의 인증 실패·예상치 못한 상태/연결 변화·자원 임계값의 정적 규칙, Light에 보고; Agent/LLM 장애와 독립 |
| RYZ-AGT-001 | P1 | 시간/횟수 제한 안에서 가설 및 추가 읽기 도구 선택 |
| RYZ-AGT-002 | P1 | 허용 도구만 사용, 로그와 모델 출력은 비신뢰 입력; 외부 전송 기본 비활성 |
| RYZ-EVT-001 | P1 | 근거, 대상 ID, 관측 시각, 심각도, confidence, 불확실성, 제안 조치 보고 |
| RYZ-EVT-002 | P1 | Light에 인증 전달, 유한 재시도 및 실패 표시 |
| LGT-EVT-001 | P1 | Ryuzaki 규칙/Agent 보고 인증·검증·중복 억제, 관련 보고를 사건에 묶음 |
| LGT-POL-001 | P1 | 대응 정책 및 영향 범위 검토, 관리자 명시 승인/반려; Core 없이 승인 가능 |
| LGT-ACT-001 | P1 | 승인된 격리 및 대상 컨테이너 종료 요청을 Controller에 직접 제출; 실제 검증 |
| LGT-ACT-002 | P1 | 정책 격리와 실제 실행/연결 상태 분리 |
| LGT-ACT-003 | P1 | 원인 제거 검토·승인 후 해제; 자동 시작 없음 |
| LGT-ACT-004 | P1 | 보안 목적 연결 차단: 격리·중지, 승인된 전용 Docker 네트워크 연결만 필요 시 해제·검증; 호스트 방화벽 제외 |
| LGT-AUD-001 | P1 | 사건/승인/조치/결과 기록 및 Controller 명령 ID로 추적 |
| RTC-001 | P0 | 독립 Controller 및 유일 Socket 접근; 주체별 고정 API·허용 대상 |
| RTC-002 | P0 | 등록/연결/설정 제어 상태와 감사의 권위 저장; 임의 설정 경로 금지 |
| RTC-003 | P1 | 격리 먼저 영속화, 이후 중지/차단; 일반 시작/재등록/연결 변경 거부; 실패에도 격리 유지 |
| RTC-004 | P0/P1 | 단일 변경 직렬화 및 명령 ID/본문 지문 멱등, 장애 시 실제 상태 대조, 미확인 명시 |
| RTC-005 | P1 | Core 중단 상태에서도 Light 승인·직접 집행·검증·감사 가능(Controller, Light, Docker 정상 전제) |
| LGT-INC-001 | P1 | 사건 상태, 정책 버전, 관련 보고, 대응·복구 결과 관리 |

## 4. 연동 및 비기능

INT-001~009: Ringo 독립 영상 제공, Misa 독립 URL 설정, 단일 영상/단일 Eyes 및 카메라별 추적 분리, Eyes 모델별 한 실행 객체와 복수 소비자, 유한 FIFO·만료·포화 응답, 헬스/큐/모델 조회, 유한 재시도 및 낡은 프레임 폐기, 동일 이미지 및 선택적 분석 이벤트 전송. Watari 관리 계층은 영상·추론 경로에 없다. 초기 큐 16, 소비자당 진행 요청 1, 대기 500ms는 시험용 제안이며 실측 후 조정.

NFR-001~011: 독립 실행; 2개 이상 Misa/Eyes; Controller만 Socket; 사설망/인증; 영속 상태; 유한 타임아웃; 정적 CPU/RAM/GPU; 네 서비스 분리; 읽기 전용 모델/비밀 보호; 제어 일관성; 성능 실측. SRS의 AT-01~26을 인수 기준으로 사용한다.

## 5. 제한·결정

컨테이너 중지는 내부 침입 프로세스를 포함한 컨테이너 전체 중지이며, 특정 PID 강제 종료나 호스트 방화벽/외부 침입자 추적은 제외한다. 네트워크 차단은 사전 승인된 전용 Docker 네트워크에 한정하며 모든 네트워크 트래픽 차단을 보장하지 않는다. 컨테이너 삭제·생성·자동 복제·Kubernetes·자동 보안 집행·전체 DB/감사 삭제 제외. Controller/Docker/호스트 장애에는 Light의 물리 집행을 보장하지 않는다. Docker root/CLI 우회 및 Controller 자체 침해는 별도 위험이다. Rev. 1 대비 DB 소유권, Light 독립 승인 UI/API 및 Controller의 설정 파일 권한은 이번 구현 설계 제안이다.

## 기술 근거

- Docker daemon 접근 보호: https://docs.docker.com/engine/security/protect-access/
- Docker 권한 제어: https://docs.docker.com/engine/extend/plugins_authorization/
- Docker SDK: https://docker-py.readthedocs.io/en/stable/containers.html
- Docker 네트워크: https://docs.docker.com/engine/network/
- SQLite FK: https://www.sqlite.org/foreignkeys.html
- NIST SP 800-61r3: https://csrc.nist.gov/pubs/sp/800/61/r3/final (탐지·대응·복구 책임 분리의 참고, 준수 인증 아님)
- OWASP Agentic AI: https://genai.owasp.org/ (에이전트 최소 권한 참고)


## Implementation addendum

Version/compatibility inspection, Eyes telemetry, recovery reconciliation, policy revisions, manual closure and backup verification are implemented as development features. Ringo full Compose group control is outside scope. See [acceptance record](OPERATIONS-AND-ACCEPTANCE.md).

## 단일 호스트에서의 집행 분리 · 목표

| ID | 시작 조건 | 결정과 출력 | 실패 시 |
|---|---|---|---|
| WF-01 | Ryuzaki 보고 접수 | 사건에서 증거 출처와 불확실성을 보존하고 정책별 경로를 하나만 배정 | 출처와 대상 확인 전 보류 |
| WF-02 | 사전 승인된 저영향 작업 | Light가 유효한 정책·권한 세대와 함께 요청 | 감독 불가 시 자율 의뢰 보류 |
| WF-03 | 개별 확인 필요 | [Mikami](mikami/FDS.md)가 영향과 복구 조건을 제시하고 승인·실행을 구분 | 기한 또는 범위가 바뀌면 새 검토 |
| WF-04 | 과잉 집행 의심 | [Matsuda](matsuda/FDS.md)가 독립 관측을 대조하고 단계적으로 검토 | 불확실한 경우 최종 정지 금지 |
| WF-05 | 권한 변경과 실행 경합 | Runtime이 현재 권한과 조치 ID를 확인해 결과 기록 | 이미 접수된 요청은 조회만 허용 |
