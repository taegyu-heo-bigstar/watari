# Watari 설계 문서 · 0.0.1

[모델 설정과 정기 보안 검토](LLM-AND-REVIEWS.ko.md) · 데이터 범위, 예산, 한국 시간 예약과 Light 검토함

**[현재 실행과 설치](OPTIONAL-SERVICES.ko.md)** — Core와 Kira Task Force가 기본 실행된다. 감시와 사건 분석, 확인집행과 자율 관측 감독은 선택할 수 있다. [구현 현황](IMPLEMENTATION.md) · [운영과 인수 시험](OPERATIONS-AND-ACCEPTANCE.md) · [버전](VERSIONING.md)

**[기존 Compose 구성과 감독 정책](GOVERNANCE.ko.md)** — 기존 승인 경로를 Mikami에 배정하고 Light의 읽기 전용 자율 관측을 Matsuda가 감독한다. [정책 원칙](SINGLE-HOST.ko.md)과 실제 구현 범위를 구분한다.

## 작업 계획

[단일 설치와 보안 서비스 선택 실행](OPTIONAL-SERVICES-PLAN.ko.md) · 신규 설치 시 필수 두 서비스만 실행하는 목표, 역할별 기동 조건, 단계별 작업과 이전·인수 시험을 정리한 구현 계획과 검증 기준이다.

## 공통 명세

| 문서 | 목적 |
|---|---|
| [기능 정의서](Watari_Functional_Specification_v0.0.1.md) · [SRS](Watari_SRS_v0.0.1.md) | 운영·보고·명령 권한과 검증 기준 |
| [SDS](Watari_SDS_v0.0.1.md) · [클래스](Watari_Class_Diagram_v0.0.1.md) | 런타임 경계와 서비스 간 의존 관계 |
| [ERD](Watari_ERD_v0.0.1.md) · [시퀀스](Watari_Sequence_Diagram_v0.0.1.md) | DB 소유권, 경합과 응답 유실 처리 |
| [화면 정의서](Watari_UI_Specification_v0.0.1.md) | 현재 운영 콘솔과 계획 화면 |
| [승인 기록과 이전](light/DEATH_NOTE.md) · [다이어그램 관리](diagrams/README.md) | 기록 해석, 원본 편집과 PNG 생성 |

## 서비스별 명세

| 역할 | 기능·요구사항·설계 | 화면·API | 도식 |
|---|---|---|---|
| Ryuzaki · 현행 | [구현](ryuzaki/README.md) · [명세](ryuzaki/SPEC.md) | [관측 화면](ryuzaki/SPEC.md) · [API](ryuzaki/API.md) | [조사와 큐](ryuzaki/DIAGRAMS.md) |
| Light · 현행과 전환 | [구현](light/README.md) · [명세](light/SPEC.md) | [승인 화면](light/SPEC.md) · [API](light/API.md) | [결정과 감사](light/DIAGRAMS.md) |
| [Mikami](mikami/README.md) · 선택 구성 | [FDS](mikami/FDS.md) · [SRS](mikami/SRS.md) · [SDS](mikami/SDS.md) | [화면](mikami/UID.md) · [API](mikami/API.md) | [검토와 집행](mikami/DIAGRAMS.md) |
| [Matsuda](matsuda/README.md) · 선택 구성 | [FDS](matsuda/FDS.md) · [SRS](matsuda/SRS.md) · [SDS](matsuda/SDS.md) | [화면](matsuda/UID.md) · [API](matsuda/API.md) | [감독과 복권](matsuda/DIAGRAMS.md) |

## 사례로 읽기

공유 Eyes의 중단 징후를 발견하면 [Ryuzaki 보고](ryuzaki/SPEC.md)에서 출처를 확인하고 [Light 사건](light/SPEC.md)에서 두 Misa의 영향을 비교한다. 분리 모드에서는 [Mikami 검토 화면](mikami/UID.md)에서 승인하고 별도로 실행한다. 요청 결과가 불분명하면 같은 명령을 조회한다. [Matsuda](matsuda/UID.md)는 Light가 요청한 자율 조치에 한해 원인과 결과를 대조한다.
