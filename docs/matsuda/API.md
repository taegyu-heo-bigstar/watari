# Matsuda API 초안

[목표 설계](README.md) · 현재 배포에 없는 상대 경로다. 조회, 검토 요청, 권한 적용, 복권 권한은 분리한다. Light에는 이들 변경 권한을 주지 않는다.

| 소유자 | 메서드와 경로 | 입력 | 결과 |
|---|---|---|---|
| Matsuda | GET /oversight | 조회자, 상태 필터와 cursor | 현재 관측 시각과 사건 목록 |
| Matsuda | GET /oversight/{id} | 조회자, 감독 사건 ID | 출처별 근거·반대 근거·결정 사유·변경 요청 참조 |
| Matsuda | POST /oversight/{id}/review | 관리자, revision과 검토 사유 | 202 재평가 요청. 집행 명령이 아님 |
| Matsuda | POST /oversight/{id}/reinstate | 관리자, expected_epoch, 원인·시정·시험 참조, confirm=true | 202 복권 검토 접수. Runtime 확인 전까지 권한 유지 |
| Runtime | GET /authorities/light | 승인된 내부 서비스 | state, epoch, observed_at 및 요청별 결과 |
| Runtime | POST /authorities/light/transitions | 감독 전용 자격 또는 별도 관리자 복권 근거 | 요청 ID, 적용된 상태·세대, 실제 적용 시각 |

권한 변경 요청의 논리적 예시다. 호출자 신원은 인증 문맥에서 확인하고 본문의 역할 주장은 사용하지 않는다.

```json
{"request_id":"T-18","oversight_id":"S-42","expected_epoch":7,"requested_state":"RESTRICTED","assessment_id":"A-9"}
```

```json
{"request_id":"T-18","state":"RESTRICTED","epoch":8,"applied_at":"2026-12-16T09:12:00Z"}
```

동일 ID와 같은 내용은 이전 결과를 반환한다. 다른 내용이나 세대 충돌, 해소되지 않은 복권 조건은 409, 권한 부족은 403, 필수 참조 누락은 422다. 503 또는 응답 유실 시 유효 상태와 해당 요청의 결과를 조회한다. 감독 기록에는 증표 원문을 남기지 않는다.

[화면](UID.md) · [상태와 경합](SDS.md)
