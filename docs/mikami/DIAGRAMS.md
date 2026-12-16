# Mikami 데이터와 동작

[목표 설계](README.md) · 서비스 내부 키와 외부 사건·명령 참조를 구분한다. [API](API.md) · [상세 설계](SDS.md)

## MK-D01 · 검토와 집행 의뢰 ERD

![MK-D01 · 검토와 집행 의뢰 ERD](../diagrams/images/mikami/DIAGRAMS/01.png)

[Mermaid 원본](../diagrams/sources/mikami/DIAGRAMS/01.mmd)

검토 접수 시 보고 참조가 하나 이상 필요하다. 승인만으로 DISPATCHES가 생성되지는 않는다.

## MK-D02 · 검토 서비스 클래스

![MK-D02 · 검토 서비스 클래스](../diagrams/images/mikami/DIAGRAMS/02.png)

[Mermaid 원본](../diagrams/sources/mikami/DIAGRAMS/02.mmd)

MK-F01~03은 ReviewService, MK-F04~05는 DispatchService가 소유한다. RuntimeClient를 통해서만 실행을 요청한다.

## MK-D03 · 건별 승인과 응답 유실

![MK-D03 · 건별 승인과 응답 유실](../diagrams/images/mikami/DIAGRAMS/03.png)

[Mermaid 원본](../diagrams/sources/mikami/DIAGRAMS/03.mmd)

과거 요청의 결과를 모르면 보완 조사를 먼저 하고 새로운 명령을 발행하지 않는다.

## MK-D04 · 검토 상태

![MK-D04 · 검토 상태](../diagrams/images/mikami/DIAGRAMS/04.png)

[Mermaid 원본](../diagrams/sources/mikami/DIAGRAMS/04.mmd)

RESOLVED는 성공 또는 실패 여부를 확인한 상태다. 거절·보완·만료·무효화는 해당 검토의 종결이며 새 제안은 새 검토 ID를 갖는다.
