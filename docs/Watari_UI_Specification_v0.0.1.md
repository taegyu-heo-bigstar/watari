# Watari — 화면정의서

> [현행 기본 구성](OPTIONAL-SERVICES.ko.md) · Core의 시스템 설정 → 보안 서비스(/ui/services)에서 목표·실제 상태, 권한, 보고와 최근 변경을 표시한다. 관리자는 선행 역할과 연쇄 중지 목록을 확인하고 적용한다. 조회자는 설정을 변경할 수 없다. 아래 고정 배치와 직접 승인 흐름은 기존 구성에 해당한다.

> [집행 권한 분리 모드](GOVERNANCE.ko.md)에서 제공하는 기능과 실행 절차를 확인한다. 아래 명세에는 목표 설계가 포함된다.

| 항목 | 값 |
|---|---|
| 문서 ID | WATARI-UI-001 |
| 제품 버전 | 0.0.1 (MVP) |
| 문서 개정 | Rev. 3 + 단일 호스트 설계 보완 |
| 작성일 | 2026-12-15 |
| 상태 | 기존 목표 명세와 후속 설계. [현행 동작](IMPLEMENTATION.md) · [집행 분리](SINGLE-HOST.ko.md) |

## 1. 화면 원칙

Core 관리자 웹은 운영·통합 조회 중심, Light는 별도 인증 및 승인 웹/API를 제공한다. Core 중단 시 Light 직접 접속 주소(배포 시 확정)를 운영자에게 사전 안내한다. Core가 보안 승인권을 대리 행사하지 않는다. Runtime에는 브라우저용 제어 UI를 공개하지 않는다.

![1. 화면 원칙](diagrams/images/Watari_UI_Specification_v0.0.1/01.png)

[Mermaid source](diagrams/sources/Watari_UI_Specification_v0.0.1/01.mmd)

## 2. 화면 목록

| ID | 소유/단계 | 구성 및 동작 |
|---|---|---|
| UI-001 | Core P0 | 로그인/로그아웃, 실패/만료, 운영 권한 |
| UI-002 | Core P0/P1 | 등록/실행/헬스/격리 집계; Runtime/Core/Ryuzaki/Light 별 헬스 및 마지막 확인; 장애 분리 |
| UI-003 | Core P0 | 인스턴스 검색·필터·등록·상세·시작/중지/재시작·등록 해제 확인 |
| UI-004 | Core P0/P1 | 논리 ID/정확 Docker ID, 실제 실행·헬스·격리, 연결 영향·CPU/RAM·최근 로그 |
| UI-005 | Core P0 | Misa별 영상 URL/Eyes, 목표/검증 연결, 저장·변경·선택 해제, 타 소비자 영향 |
| UI-006 | Core P0 | Eyes 헬스/모델/큐 사용량 및 소비자, 미확인 표시 |
| UI-007 | Core P0 | 모델 ID/버전/경로/해시 등록·조회; 파일 업로드/삭제 금지 |
| UI-008 | Core P0 | 운영/데이터 감사 통합 조회, 출처/명령 ID/시각/결과; 수정·삭제 없음 |
| UI-009 | Core P1 | 분석 이벤트 검색, 선택/전체 메타데이터 삭제 범위·건수 확인; 감사 보존 |
| UI-010 | Core P1 | Ryuzaki 규칙·Agent 보고 읽기, 출처·근거·불확실성·심각도 표시 |
| UI-011 | Light P1 | 사건·위협 검토, 조치 및 정확한 대상/영향 확인, 관리자 승인·반려 |
| UI-012 | Light P1 | 열린 격리, 실제 실행/네트워크 상태, 결과/실패 사유, 복구 검토·해제 승인 |
| UI-013 | Light P1 | 독립 로그인, 권한/만료, Runtime 연결 상태; Core 없는 직접 접근 |
| UI-014 | Light P1 | 사건 목록/정책 버전 관리, 관련 보고, 조치 이력, 복구 검토 및 사건 종결 |

Core UI-010/008에서 Light 승인 화면 링크 제공. UI-011/012는 Light 원본 UI이며 Core에는 읽기 요약만 제공한다.

## 3. 화면 상세 예시 (가상 값)

```text
WATARI / 대시보드
Core: ONLINE   Runtime: ONLINE   Ryuzaki: ONLINE   Light: ONLINE
등록 6 / 실행 5 / 헬스 미확인 1 / 열린 격리 1
ID           유형       Docker     Health       Security
misa-01      Misa       RUNNING    HEALTHY      NORMAL
misa-02      Misa       EXITED     UNKNOWN      QUARANTINED
eyes-01      Eyes       RUNNING    HEALTHY      NORMAL
[연결 관리] [감사] [Light 독립 화면 열기]
```

```text
LIGHT / 사건 검토                         [로그아웃]
Core: OFFLINE   Runtime: ONLINE   Light: ONLINE
INC-001   대상 misa-02 / Docker ID 전체 보기
보고 출처: RYUZAKI_RULE, RYUZAKI_AGENT
근거/관측 시각 / 불확실성 / 관련 보고 / 정책 버전
제안 조치: 격리 후 컨테이너 중지
옵션: 승인된 전용 네트워크 차단 (네트워크 ID 및 영향)
[범위 확인] [승인] [반려]
승인 ID: ...  집행 명령 ID: ...
격리 정책: QUARANTINED   실제 실행: EXITED
집행 결과: SUCCEEDED     확인 시각: ...
[복구 검토] [해제 승인]  ※ 해제는 자동 시작하지 않음
```

## 4. 공통 모달 및 권한

MD-01 등록 대상/ID 확인, MD-02 제어 및 소비자 영향 확인, MD-03 등록 해제(컨테이너 삭제 아님), MD-04 연결 변경/해제 및 중지 안내, MD-05 모델 등록 경로, MD-06 Light 대응 승인/반려 및 영향 범위, MD-07 격리 해제/복구 조건, MD-08 분석 삭제 범위·건수/최종 확인. 승인 화면에 action ID, 대상 Docker ID, 정책 버전, 조치, 네트워크 및 의존 소비자를 명시. 승인 전 미집행. 만료/대상 변경 시 재승인 요구. Light UI에서 정상 시작/재시작 버튼 제공하지 않음. Core에서 보안 격리/해제 버튼 제공하지 않음.

## 5. 상태 및 오류

| 조건 | 표시/조작 |
|---|---|
| Core OFFLINE | Core 조작 불가; Light 직접 URL 안내(사전 운영 안내 포함) |
| Runtime OFFLINE | 양쪽 실제 집행 불가, 접수/미확인/실패 구분; 성공 표시 금지 |
| Light OFFLINE | Core 운영 및 Ryuzaki 탐지 지속 가능, 보안 승인/집행 불가, 기존 격리 유지 |
| Ryuzaki OFFLINE | 규칙 및 Agent 감시 불가; Light 기존 사건 대응 가능 |
| QUARANTINED+RUNNING | 중지 실패/미확인 경고, 일반 시작/재시작/연결 변경 비활성 |
| 명령 응답 유실 | 명령 ID로 조회, 무조건 재전송 금지 |
| 연결 해제 | 정지 및 필수 미할당 표시, 미할당 시작 거부 |
| 분석 삭제 | 실패 롤백/건수/감사 표시, 보안 기록 보존 |

색상만으로 상태 구별하지 않으며 시각·데이터 출처를 표시한다. 웹 테마/프론트 프레임워크 최종 TBD, Jinja2 권장. 브라우저에 서비스 토큰 노출 금지, 별도 Light 세션 및 CSRF 검증, 승인 사설망으로 제한.

## 6. 인수 시험 및 추적

UIT-01~14: 로그인, 대시보드/장애, 등록, 제어, 연결 변경, Eyes 지표, 모델, 감사, 분석 조회, 위협 조회, 승인/반려, 격리/해제, 오류, Core 장애 후 복구(AT-01~16). UIT-15 연결 해제(AT-17), UIT-16 탐지 출처(AT-18/19), UIT-17 중복 승인/결과(AT-20), UIT-18 분석 삭제(AT-21), UIT-19 Core 중단 중 Light 독립 로그인/승인/집행 조회(AT-22), UIT-20 역할별 UI/API 우회 거부(AT-23/24), UIT-21 Runtime 오류 및 UNKNOWN(AT-25), UIT-22 네트워크 승인 범위 및 복구 검토(AT-26). 실제 UI 및 통합 시험 미수행.

## 기술 근거

- Docker daemon 접근 보호: https://docs.docker.com/engine/security/protect-access/
- Docker 권한 제어: https://docs.docker.com/engine/extend/plugins_authorization/
- Docker SDK: https://docker-py.readthedocs.io/en/stable/containers.html
- Docker 네트워크: https://docs.docker.com/engine/network/
- SQLite FK: https://www.sqlite.org/foreignkeys.html
- NIST SP 800-61r3: https://csrc.nist.gov/pubs/sp/800/61/r3/final (탐지·대응·복구 책임 분리의 참고, 준수 인증 아님)
- OWASP Agentic AI: https://genai.owasp.org/ (에이전트 최소 권한 참고)


## Implementation note

Core and Light now have independent MVP operations pages with separate sessions, CSRF, API results and version/observation/policy controls. The full target UI and UIT matrix remain to be verified; see [acceptance record](OPERATIONS-AND-ACCEPTANCE.md).

## 현재 콘솔과 후속 운영 화면

현행 Core와 Light는 별도 `/ui` 로그인과 명령 선택 폼을 제공한다. [실제 화면 목록](../watari_common/web.py)에서 사용할 수 있는 경로를 확인한다. 다음 화면은 계획이다.

| 화면 | 표시 및 조작 | 제한·오류 |
|---|---|---|
| W-UI-A 서비스 상세 | 제품 버전·등록 버전·커밋·관측 시각·실제 제어 범위. 게이트웨이와 백엔드 각각 표시 | 관측 만료 시 UNKNOWN. 그룹 전체 종료로 표시하지 않음 |
| W-UI-B 스트림 연결 | Ringo 또는 외부 입력, Eyes, 소비자 수, 주 출력과 실제 수신 시각 | 변경 실패 시 파일 복원과 재생 재개를 분리해 표시 |
| W-UI-C 사건 | [보고 근거](ryuzaki/SPEC.md), [배정 경로](light/SPEC.md), 정책과 미확인 명령 | 선택한 서비스의 관리자 권한을 별도로 확인 |
| W-UI-D 확인집행 | [검토함·상세·결과](mikami/UID.md) | 제안·승인·집행을 구분 |
| W-UI-E 감독 | [근거·권한·복권](matsuda/UID.md) | 관측 불가와 정지 확인을 구분 |
