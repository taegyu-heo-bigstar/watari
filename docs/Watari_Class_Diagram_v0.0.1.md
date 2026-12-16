# Watari 클래스와 책임 경계

> [집행 권한 분리 모드](GOVERNANCE.ko.md)에서 제공하는 기능과 실행 절차를 확인한다. 아래 명세에는 목표 설계가 포함된다.

[통합 설계](Watari_SDS_v0.0.1.md) · 현재 Python 구조와 향후 분리할 서비스의 논리 타입을 구분한다.

## 현재 · Runtime과 감시 서비스

![현재 · Runtime과 감시 서비스](diagrams/images/Watari_Class_Diagram_v0.0.1/01.png)

[Mermaid 원본](diagrams/sources/Watari_Class_Diagram_v0.0.1/01.mmd)

DB와 Client는 공통 타입이다. 실제 인스턴스와 자격은 프로세스마다 분리한다. Core와 Light의 라우트는 create_app 안에서 구성한다.

## 계획 · 조치 배정과 권한 대조

![계획 · 조치 배정과 권한 대조](diagrams/images/Watari_Class_Diagram_v0.0.1/02.png)

[Mermaid 원본](diagrams/sources/Watari_Class_Diagram_v0.0.1/02.mmd)

ReviewService와 DispatchService는 Mikami, OversightService는 Matsuda에 속한다. 변경 명령이 접수되는 최종 경계는 RuntimeAuthority다.
