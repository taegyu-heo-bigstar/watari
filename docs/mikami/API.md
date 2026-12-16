# Mikami API

[선택 구성](../GOVERNANCE.ko.md) · 127.0.0.1 포트 8103. 관리자 세션의 변경 요청에는 CSRF 검증을 적용한다. 서비스 간 접수 권한과 관리자 결정 권한을 분리한다. 시각은 Unix 초로 반환한다.

| 메서드와 경로 | 권한과 요청 | 응답 |
|---|---|---|
| POST /reviews | 사건 배정 서비스. case_id, action_id, policy_version, scope, evidence_refs, recovery_plan | 201로 review_id, revision, PENDING 반환. 동일한 재접수는 200 |
| GET /reviews | 열람자. state, target_id, cursor 선택 | 200으로 items와 next_cursor |
| GET /reviews/{id} | 열람자 | 200으로 고정 범위와 현재 범위, 상태, 결정, 기한 |
| POST /reviews/{id}/decision | 관리자. revision, decision, reason, confirm | 200으로 상태와 새 revision, 승인 시 expires_at |
| POST /reviews/{id}/dispatch | 관리자. revision, confirm=true | 202로 command_id 및 상태 반환. 결과 확인 시 최종 상태, 응답 유실 시 DISPATCHING |
| POST /reviews/{id}/reconcile | 관리자 | 원장 대조 및 Light 기록 동기화. 재집행 없음 |
| GET /reviews/{id}/result | 열람자 | 200으로 관측 결과 또는 UNKNOWN. 읽기만 수행 |

결정 값은 APPROVE, REJECT, REQUEST_EVIDENCE 중 하나다. 모든 결정에는 명시적 확인이 필요하다. 대상 범위는 서버가 보관하는 제안에서 읽는다. 결정 본문에서 변경할 수 없다. revision은 검토 수정 번호이고 registry_version은 컨테이너 등록 버전이다.

```json
{"revision":3,"decision":"APPROVE","reason":"영향받는 두 스트림과 복구 계획 확인","confirm":true}
```

```json
{"review_id":"V-3","revision":4,"state":"APPROVED","expires_at":1797411900}
```

403은 권한 또는 세션 확인 실패, 404는 대상 없음, 409는 버전 충돌·기한 만료·범위 변경, 422는 입력 오류다. 의뢰 전 의존 서비스가 응답하지 않으면 503을 반환한다. 접수 여부가 불명확한 경우에는 command_id를 제공해 조회로 유도한다. 시간 예시는 UTC이며 승인 기한은 적용한 정책으로 정한다.

[상태도](DIAGRAMS.md) · [화면](UID.md)
