# Matsuda 데이터와 동작

[목표 설계](README.md) · 감독 사건의 상태와 Runtime이 확인한 집행 권한을 구분한다. [API](API.md) · [상세 설계](SDS.md)

## MT-D01 · 감독 사건과 결정 ERD

![MT-D01 · 감독 사건과 결정 ERD](../diagrams/images/matsuda/DIAGRAMS/01.png)

[Mermaid 원본](../diagrams/sources/matsuda/DIAGRAMS/01.mmd)

origin_id는 최초 자료를 식별한다. 동일 자료의 재전송은 근거 수를 늘리지 않는다. 권한의 최종 상태는 Runtime에서 관리한다.

## MT-D02 · 감독 서비스 클래스

![MT-D02 · 감독 서비스 클래스](../diagrams/images/matsuda/DIAGRAMS/02.png)

[Mermaid 원본](../diagrams/sources/matsuda/DIAGRAMS/02.mmd)

근거 수집과 권한 변경을 별도 인터페이스로 분리한다. 기록 전용 시험에서는 AuthorityClient를 모의 구현으로 교체한다.

## MT-D03 · 제한 이후 최종 검토와 복권

![MT-D03 · 제한 이후 최종 검토와 복권](../diagrams/images/matsuda/DIAGRAMS/03.png)

[Mermaid 원본](../diagrams/sources/matsuda/DIAGRAMS/03.mmd)

응답 유실 시 요청 ID로 결과를 조회한다. 복권 신청과 실제 적용을 구분한다.

## MT-D04 · 감독 단계와 복권

![MT-D04 · 감독 단계와 복권](../diagrams/images/matsuda/DIAGRAMS/04.png)

[Mermaid 원본](../diagrams/sources/matsuda/DIAGRAMS/04.mmd)

관찰·우려는 감독 단계다. 감독 정보 자체를 읽지 못하면 자율 요청을 보류하되 사건을 SUSPENDED로 단정하지 않는다.
