# Watari 설계 문서 — v0.0.1 Rev. 3

2026-12-15. 사용자 승인 아키텍처: Watari (Core + Runtime) / Ryuzaki (Rule + Agent) / Light. Rev.1을 대체하는 통합 개정본. 구현 소스는 포함하지 않는다.

| 문서 | 링크 |
|---|---|
| 기능정의서 | [FS](Watari_Functional_Specification_v0.0.1.md) |
| 요구사항 | [SRS](Watari_SRS_v0.0.1.md) |
| 설계 | [SDS](Watari_SDS_v0.0.1.md) |
| 데이터 모델 | [ERD](Watari_ERD_v0.0.1.md) |
| UI | [UI](Watari_UI_Specification_v0.0.1.md) |
| 시퀀스 | [SD](Watari_Sequence_Diagram_v0.0.1.md) |

핵심 변경: 독립 Kira Task Force만 Docker Socket 접근, Light 직접 승인/집행 경로, Core 장애 시 보안 대응 가능(나머지 정상 전제), 권위 DB 소유권 분리 및 격리 우선. Core의 일반 연결 해제·분석 데이터 삭제 유지, Ryuzaki에 정적 감시 및 동적 읽기 전용 조사 통합. 호스트 PID 제어, 전체 DB 삭제, 자율 집행은 MVP 제외. 인증 세부·모델/프레임워크·연동·성능은 미확정. 네 DB 및 Light 독립 승인 UI는 개정 과정의 설계 결정이다. 시험 미수행.

## 서비스별 실제 구현 문서 (AS-IS)

아래 문서는 목표 설계와 구분하며 v0.0.1 개발 프리뷰의 소스 및 CI 결과를 기준으로 한다.

| 서비스 | 구현 구조·권한·시험 | API·설정 | 기능 및 구조 다이어그램 |
|---|---|---|---|
| Ryuzaki | [구현 문서](ryuzaki/README.md) | [API](ryuzaki/API.md) | [DIAGRAMS](ryuzaki/DIAGRAMS.md) |
| Light | [구현 문서](light/README.md) | [API](light/API.md) | [DIAGRAMS](light/DIAGRAMS.md) |

[전체 구현 현황](IMPLEMENTATION.md). 위 설계 문서의 미수행 표시는 설계 작성 당시 기준이며, 이후 실제 시험 결과는 구현 문서를 참고한다.

[Rev. 3 변경 및 이전 안내](REV3.md)

실행 계층의 고유명은 **Kira Task Force** (`kira-task-force`), 기술적 역할명은 Runtime Controller이다.

- [Light Death Note 스키마·기록 정책·마이그레이션](light/DEATH_NOTE.md)
