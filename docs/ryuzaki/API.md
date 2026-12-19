# Ryuzaki — API 및 설정

[모델 설정과 정기 검토 API](../LLM-AND-REVIEWS.ko.md) · 관리자 전용 GET /llm/usage, GET /security-reviews, GET /security-reviews/{review_id}, POST /security-reviews/run

- 문서 ID: RYZ-API-001
- 제품 버전: v0.0.1 Development Preview
- 작성일: 2026-12-15
- 기준: Rev. 3 역할 개편; 기존 기능의 시험 근거는 아래 참조.
- 성격: AS-IS 구현 문서. [SRS](../Watari_SRS_v0.0.1.md), [SDS](../Watari_SDS_v0.0.1.md)의 목표 설계와 구분한다.

## 1. 공개 인터페이스 (호스트 loopback)

Base URL: http://127.0.0.1:8102. OpenAPI 문서: /docs, /openapi.json. 기본 Swagger UI는 인증된 운영자 전용 대시보드를 대체하지 않는다. 변경 또는 조사 API에는 Authorization: Bearer <RYUZAKI_ADMIN_TOKEN>을 사용한다. 아래 값은 모두 예시다.

| Method | Path | 권한 | 동작 |
|---|---|---|---|
| GET | /health | 토큰 없음 | status, planner 반환 |
| GET | /readiness | 토큰 없음 | DB와 Runtime 확인 |
| GET | /version | 관리자 | 구성요소 버전 |
| POST | /monitor/poll | Ryuzaki 관리자 토큰 | 규칙 기반 검사 및 보고 큐 전달 |
| POST | /investigate/{sid} | Ryuzaki 관리자 토큰 | 등록 대상 조사, 필요한 경우 Light 보고 |

응답 예시:

```json
{"target_id":"misa-01","report":null,"observations":1}
```

전송 완료 시 report에는 Light의 case_id와 호환 별칭 incident_id가 포함된다. 전송 보류 시 queued_reports를 확인한다. observations는 성공적으로 수집한 관측 목록의 길이다. 대상 없음, 입력 오류, 권한 거부 및 업스트림 오류는 HTTP 오류로 반환한다.

## 2. 내부 계약

| 호출 서비스 | Method / Path | 인증 |
|---|---|---|
| Runtime | GET /instances | RUNTIME_RYUZAKI_TOKEN |
| Runtime | GET /instances/{sid} | RUNTIME_RYUZAKI_TOKEN |
| Runtime | GET /observations/{sid} | RUNTIME_RYUZAKI_TOKEN |
| Light | POST /reports | LIGHT_RYUZAKI_TOKEN (Agent) 또는 LIGHT_RYUZAKI_RULE_TOKEN (규칙) |
| Local model (선택) | POST /api/generate | 현 구현에 별도 인증 헤더 없음; 신뢰된 사설망 필요 |

Light 보고 예시:

```json
{
  "event_id": "example-event-id",
  "target_id": "misa-01",
  "docker_id": "<registered-full-docker-id>",
  "severity": "medium",
  "evidence": "State=restarting; process_count=None; planner_requested_report=False",
  "uncertainty": "Anomaly or planner suspicion is not proof of intrusion. Baseline and operator review required."
}
```

event_id는 실제로 해시 생성. Light는 토큰으로 출처를 식별한다. 모델 자체의 confidence, PID 목록, timestamp가 별도 보고 필드로 구현된 것은 아니다.

## 3. 환경변수

| 이름 | 기본값/제약 |
|---|---|
| RUNTIME_URL | http://kira-task-force:8000 (코드 기본값) |
| LIGHT_URL | http://light:8000 (코드 기본값) |
| RUNTIME_RYUZAKI_TOKEN | 필수, 32자 이상 |
| LIGHT_RYUZAKI_TOKEN | Agent 보고, 필수 32자 이상 |
| LIGHT_RYUZAKI_RULE_TOKEN | 규칙 보고, 필수 32자 이상 |
| RYUZAKI_ADMIN_TOKEN | 필수, 32자 이상 |
| RYUZAKI_LOCAL_LLM_URL | 빈 값이면 휴리스틱; 선택적 사설 HTTP URL |
| RYUZAKI_LOCAL_LLM_MODEL | URL 지정 시 필수, 모델명 최대 128자 |

Compose는 URL 기본값을 내부 서비스 DNS로 사용하며, 별도 환경변수 주입 없이는 .env의 RUNTIME_URL/LIGHT_URL 변경만으로 덮어쓰지 않는다. 토큰은 서로 다른 난수로 발급하고 커밋하지 않는다. Ollama에는 별도 서버와 도달 가능한 사설 네트워크가 필요하다.

## 4. 운용 확인

```bash
docker compose -f compose.legacy.yaml ps ryuzaki
curl -fsS http://127.0.0.1:8102/health
# 등록된 대상의 조사 (토큰은 운영자 환경에 안전하게 설정)
curl -fsS -X POST -H "Authorization: Bearer ${RYUZAKI_ADMIN_TOKEN}" \
  http://127.0.0.1:8102/investigate/misa-01
```

수동 조사도 위협 보고를 생성할 수 있다. 실제 종료/격리는 하지 않는다. 모델 연동 및 조사 실패 시 컨테이너 로그를 확인하고, 모델 의심 결과를 실제 침입으로 간주하지 않는다.

소스: [service.py](../../ryuzaki/service.py), [main.py](../../ryuzaki/main.py), [공통 인증 및 HTTP](../../watari_common/common.py).
