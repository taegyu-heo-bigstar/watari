# Light — API 및 설정

[모델 권고와 검토함](../LLM-AND-REVIEWS.ko.md) · 관리자 전용 GET /llm/usage, GET /security-reviews, GET /cases/{case_id}/advice. POST /security-reviews는 Ryuzaki Agent 토큰으로만 접수한다.

- 문서 ID: LGT-API-001
- 제품 버전: v0.0.1 Development Preview
- 작성일: 2026-12-15
- 기준: Rev. 3 역할 개편; 기존 기능의 시험 근거는 아래 참조.
- 성격: AS-IS 구현 문서. [SRS](../Watari_SRS_v0.0.1.md), [SDS](../Watari_SDS_v0.0.1.md)의 목표 설계와 구분한다.

## 1. 인터페이스

Base URL: http://127.0.0.1:8101. OpenAPI: /docs, /openapi.json. 인증은 Authorization: Bearer <token>. 관리자는 LIGHT_ADMIN_TOKEN, 보고자는 LIGHT_RYUZAKI_RULE_TOKEN 또는 LIGHT_RYUZAKI_TOKEN을 사용한다.

| Method | Path | 권한 | 기능 |
|---|---|---|---|
| GET | /health | 없음 | 앱 상태 |
| POST | /reports | Ryuzaki 규칙/Agent 보고 토큰 | 보고 접수, case_id 반환 |
| GET | /cases | 관리자 | 사건 목록 |
| GET | /cases/{iid} | 관리자 | 사건, 보고, 조치 요약 |
| POST | /cases/{iid}/death-note | 관리자 | 조치 제안, scope 및 entry_id 반환 |
| POST | /death-note/{aid}/approve | 관리자 | 명시 승인, 만료 시각 반환 |
| POST | /death-note/{aid}/reject | 관리자 | 반려 |
| POST | /death-note/{aid}/execute | 관리자 | 승인된 조치 집행 요청 및 결과 |
| GET | /death-note/{aid} | 관리자 | 조치 조회, 내부 claim 제외 |
| GET | /readiness | 없음 | DB 및 Runtime 준비 여부 |
| GET | /version | 관리자 | 구성요소 버전 |
| GET / POST | /policies | 관리자 | 정책 이력 조회 또는 새 버전 추가 |
| POST | /cases/{iid}/close | 관리자 | 복구 검토 후 confirm=true 및 reason으로 종결 |

정책은 allowed_operations에 release를 포함하고 approval_seconds는 정수 1~300, reason은 1~1024자다. 복구 해제에는 recovery_reason이 필요하다. 정책 변경 이후 과거 제안은 다시 검토한다.

## 2. 보고 및 조치 데이터

POST /reports 요청 (예시):

```json
{
  "event_id": "example-event-001",
  "target_id": "misa-01",
  "docker_id": "<registered-full-docker-id>",
  "severity": "medium",
  "evidence": "Unexpected runtime state",
  "uncertainty": "Operational failure is also possible"
}
```

severity는 low/medium/high/critical, evidence 1~2048자, uncertainty 1~1024자. 출처는 토큰으로 결정된다. event_id와 target_id는 공통 ID 검증 대상이다. 반환: {"case_id":"<id>","incident_id":"<id>"}.

POST /cases/{iid}/death-note 요청 예시:

```json
{"operation":"quarantine","networks":[],"reason":"abnormal runtime observation"}
```

operation은 quarantine, disconnect, release. networks는 최대 8개이며 중복 금지. disconnect 시 비어 있으면 안 되고, release 시 복구 사유와 열린 격리가 필요하다. Runtime은 실제 승인 가능 네트워크 및 대상 범위를 추가 검증한다. 반환에는 entry_id (호환 action_id), reason, cause_of_death, scope (대상·Docker ID·버전·네트워크·영향받는 소비자 등), approval=PENDING이 포함된다.

승인 요청:

```json
{"confirm":true}
```

approve는 PENDING 조치에만 허용한다. 승인 후 적용한 정책에 따른 만료 시각이 반환된다. 실행은 별도 POST /death-note/{aid}/execute 호출이며 본문이 필요 없다. 승인 또는 제안이 곧 실제 중지를 의미하지 않는다. 반환된 Runtime 명령 status를 확인한다.

## 3. 내부 Runtime 계약

| Method / Path | 목적 |
|---|---|
| GET /instances/{sid} | 등록 ID 및 실제 대상 확인 |
| GET /connections | 영향 범위 확인 |
| POST /security/quarantine | 승인된 격리·중지 |
| POST /security/disconnect | 승인된 네트워크 차단 |
| POST /security/release | 승인된 격리 해제 |
| GET /commands/{cid} | 응답 불명확 시 명령 결과 조회 |

모든 내부 호출은 RUNTIME_LIGHT_TOKEN을 사용하며 보안 조치에는 LIGHT_SIGNING_KEY로 서명한 승인 증표가 추가된다. Runtime은 Light의 일반 운영 명령을 허용하지 않는다. Core를 경유하지 않는다.

## 4. 환경변수

| 이름 | 기본값/제약 |
|---|---|
| RUNTIME_URL | http://kira-task-force:8000 (코드 기본값) |
| DB_PATH | /data/light.db (코드 기본값) |
| RUNTIME_LIGHT_TOKEN | 필수 32자 이상 |
| LIGHT_ADMIN_TOKEN | 필수 32자 이상 |
| LIGHT_RYUZAKI_RULE_TOKEN | 필수 32자 이상 |
| LIGHT_RYUZAKI_TOKEN | 필수 32자 이상 |
| LIGHT_SIGNING_KEY | 필수 32자 이상, Runtime과 같은 값 |

Light 내부 역할 토큰 세 개는 반드시 서로 달라야 한다. 나머지 서비스 토큰 및 서명 키도 목적별로 독립된 난수를 사용한다(동일 계약의 양쪽은 같은 값). .env를 커밋하거나 관리자 토큰을 외부에 공개하지 않는다. Compose 기본 배포는 loopback 접근 및 사설 관리망만 전제한다. TLS는 외부에서 구성한다. /ui는 역할별 세션과 변경 요청의 CSRF 검사를 사용한다.

## 5. 운용 확인 (읽기 전용)

```bash
docker compose -f compose.legacy.yaml ps light
curl -fsS http://127.0.0.1:8101/health
curl -fsS -H "Authorization: Bearer ${LIGHT_ADMIN_TOKEN}" \
  http://127.0.0.1:8101/cases
```

조치 제안·승인·실행은 위 계약에 따라 관리자가 대상 및 서비스 영향을 검토한 후 수행한다. 운영 환경의 임의 컨테이너에 시험 조치를 적용하지 않는다. 일회용 시험 환경에서 [compose_smoke.py](../../tests/compose_smoke.py)를 참고한다.

소스: [service.py](../../light/service.py), [main.py](../../light/main.py), [Runtime](../../runtime_controller/service.py).


## Death Note 기록 (스키마 v3)

- `POST /cases/{iid}/death-note`: `operation`, `networks`, `recovery_reason`, 선택 `reason`(최대 1024자), 선택 `cause_of_death`(최대 64자). 미지정 reason은 recovery_reason 또는 `not_specified`. 종료를 포함하는 quarantine/disconnect의 기본 사인은 `heart_attack`; release는 NULL이며 별도 사인 지정은 422. 사인은 이스터에그이며 Runtime 서명/제어 입력에 포함되지 않는다.
- `GET /death-note/{aid}`: entry_id, case_id, command_id, written_by, approved_by, victim_id, victim_docker_id, operation, reason, cause_of_death, scope, approval, result, written_at, approved_at, executed_at, death_at. 내부 claim 제외. 관리자 역할 식별자 `light-admin`은 개인 사용자 신원을 뜻하지 않는다. executed_at은 Runtime 명령 접수 시각(created_at), death_at은 실제 새 종료 전이의 확인 시각이다. 이미 종료된 대상·해제·실행 미확인에는 death_at 없음.
- 이전 /threats, /incidents, /incidents/{iid}/actions, /actions/{aid} 및 하위 승인/반려/실행 경로는 deprecated 호환 별칭이다. event_id 입력과 incident_id/action_id 응답 별칭 및 기존 서명 형식을 유지한다.
- [DB 스키마와 마이그레이션](../../light/storage.py), [기록 정책](DEATH_NOTE.md).
