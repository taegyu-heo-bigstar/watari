# Matsuda API

[선택 구성](../GOVERNANCE.ko.md) · 127.0.0.1 포트 8104. 조회, 근거 제출, 관리자 검토, 권한 적용을 분리한다. Light는 변경 권한이 없다. 시각은 Unix 초다.

| 소유자 | 메서드와 경로 | 입력 | 결과 |
|---|---|---|---|
| Matsuda | POST /admissions | Runtime의 자율 관측 제안 | 감독 ID와 지문 |
| Matsuda | POST /oversight/{id}/evidence | monitor 또는 operator 토큰 | 원천별 관측 저장, 중복 제거 |
| Matsuda | POST /oversight/{id}/reconcile | 관리자 | 보류 중인 동일 요청의 원장 대조 |
| Matsuda | GET /oversight | 조회자, 상태 필터와 cursor | 현재 관측 시각과 사건 목록 |
| Matsuda | GET /oversight/{id} | 조회자, 감독 사건 ID | 출처별 근거·반대 근거·결정 사유·변경 요청 참조 |
| Matsuda | POST /oversight/{id}/review | 관리자, revision과 검토 사유 | 202 재평가 요청. 집행 명령이 아님 |
| Matsuda | POST /oversight/{id}/reinstate | 관리자, expected_epoch, 원인·시정·시험 참조, confirm=true | 202 복권 검토 접수. Runtime 확인 전까지 권한 유지 |
| Runtime | GET /authorities/light | 승인된 내부 서비스 | state, epoch, observed_at 및 요청별 결과 |
| Runtime | POST /authorities/light/transitions | 감독 전용 자격 또는 별도 관리자 복권 근거 | 요청 ID, 적용된 상태·세대, 실제 적용 시각 |

근거 제출 필드는 origin(원천 ID), reference(자료 참조), observed_at(Unix 초), serious_impact(중대한 영향), causal_link(인과관계), policy_breach(사전 정책 위반), restriction_insufficient(제한 이후에도 지속), contrary(반대 근거)다. 각 판단 값은 기본 false다. 복권은 expected_epoch, cause, correction, test_ref, confirm=true를 요구한다.

권한 변경 요청의 논리적 예시다. 호출자 신원은 인증 문맥에서 확인하고 본문의 역할 주장은 사용하지 않는다.

```json
{"request_id":"T-18","oversight_id":"S-42","expected_epoch":7,"requested_state":"RESTRICTED","assessment_id":"A-9"}
```

```json
{"request_id":"T-18","state":"RESTRICTED","epoch":8,"applied_at":1797412320}
```

동일 ID와 같은 내용은 이전 결과를 반환한다. 다른 내용이나 세대 충돌, 해소되지 않은 복권 조건은 409, 권한 부족은 403, 필수 참조 누락은 422다. 503 또는 응답 유실 시 유효 상태와 해당 요청의 결과를 조회한다. 감독 기록에는 증표 원문을 남기지 않는다.

[화면](UID.md) · [상태와 경합](SDS.md)
