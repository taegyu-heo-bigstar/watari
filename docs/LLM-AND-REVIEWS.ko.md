# Ryuzaki와 Light의 모델 선택 및 정기 보안 검토

> [선택 실행](OPTIONAL-SERVICES.ko.md)에서는 모델 설정을 역할별 data/optional/ryuzaki.json과 light.json에 문자열로 지정한다. 아래 .env 모델 설정은 기존 고정 구성용이다. Ryuzaki를 끄면 예약 호출이 멈춘다.

Watari 0.0.1의 4개 서비스 구성과 [6개 서비스 구성](GOVERNANCE.ko.md)에서 동일하게 사용한다. 기존 영상 경로와 Docker 실행 권한은 유지한다.

## 실행 전 선택

기본값은 두 서비스 모두 휴리스틱이다. 유료 모델 호출은 공급자, 모델, 키를 명시한 서비스에서만 발생한다. 정기 검토는 기본으로 활성화된다. 외부 통신이 금지된 환경에서는 `RYUZAKI_SCHEDULED_REVIEWS=0`으로 두고 두 공급자 모두 `heuristic`으로 지정한다. 수동 보안 검토도 공개 피드를 내려받으므로 오프라인에서는 실행하지 않는다.

기존 환경에서는 [.env.example](../.env.example)의 추가 항목만 로컬 .env에 반영한다. 다음 예시는 Ryuzaki에 Gemini, Light에 OpenAI를 지정하는 경우다. 빈 모델 ID와 키는 계정에서 사용 가능한 값으로 채운 후 기동한다. .env는 저장소에 커밋하지 않는다.

```dotenv
RYUZAKI_LLM_PROVIDER=gemini
RYUZAKI_LLM_MODEL=
RYUZAKI_LLM_API_KEY=
LIGHT_LLM_PROVIDER=openai
LIGHT_LLM_MODEL=
LIGHT_LLM_API_KEY=
RYUZAKI_SCHEDULED_REVIEWS=1
LLM_TIMEOUT_SECONDS=30
LLM_MAX_DAILY_CALLS=100
LLM_DAILY_BUDGET_USD=1.00
RYUZAKI_LLM_RESERVE_USD=0.05
LIGHT_LLM_RESERVE_USD=0.05
```

| 공급자 | 연결 방식 | 요구 조건 |
|---|---|---|
| heuristic | 로컬 규칙과 기본 조사 | 키 불필요 |
| gemini | Google generateContent HTTPS | JSON Schema 지원 모델의 ID와 키. models/ 접두사 제외 |
| openai | OpenAI Chat Completions HTTPS | Structured Outputs 및 max_completion_tokens 지원 모델의 ID와 키 |
| ollama | 사설 HTTP /api/generate | 구조화 출력 지원 Ollama 서버와 모델. 각 서비스의 LLM_URL을 지정한다 |

Ollama 주소의 기본값은 `http://ollama:11434`다. DNS와 서버를 직접 준비한다. Ryuzaki 공급자 값이 비어 있고 이전 `RYUZAKI_LOCAL_LLM_URL`을 설정한 경우 기존 로컬 모델 설정을 사용한다. 다른 공급자로의 자동 전환은 없다. 잘못된 공급자명, 예산 설정 또는 필수 키 누락은 해당 서비스 시작 오류다.

기존 구성은 `docker compose -f compose.legacy.yaml`에 필요시 `-f compose.governance.yaml`을 추가한다. 설정 출력과 Docker 환경에는 비밀값이 포함될 수 있다.

## 호출 범위와 비용

- Ryuzaki는 상태가 정상인 주기적 조사에서 모델을 호출하지 않는다. 이상을 관찰하거나 관리자가 수동 조사하면 한 조사당 최대 세 번 observe, report, finish 중 하나를 받는다. observe는 현재 대상의 상태 조회만 요청한다.
- 별도 정기 검토에서는 공개 피드와 구성 정보 집계를 마친 뒤 우선순위와 관심 영역을 한 번 요청한다. 이전 결과를 덮어쓸 수 있는 도구나 셸은 제공하지 않는다.
- Light는 새 사건 보고와 검토가 필요한 정기 요약에 대해 우선순위, 영향 범위, 권고를 별도로 생성한다. 권고는 조회용이다. 승인 증표, 격리, 해제, 권한 변경이나 자동 관측을 유발하지 않는다. 같은 보고 ID는 재접수해도 두 번째로 과금 요청을 보내지 않는다.
- 모델에 보내는 항목은 허용된 상태·건강 값, CPU·메모리·프로세스 수, 보고 출처 유형과 심각도, 검토 집계와 선택지다. 원본 영상, Misa 분석 결과, 로그 본문, IP, 컨테이너 ID, 패키지 목록, 권고문 원문은 보내지 않는다. 외부 공급자는 통신에 사용한 발신 주소와 계정 정보는 볼 수 있다.
- KST 자정 기준으로 역할마다 호출 횟수와 예약 금액을 SQLite에 선기록한다. 서비스별 예산은 전체의 절반이다. 기본 설정은 외부 호출당 0.05달러를 예약하므로 각각 하루 최대 10회다. 실패한 요청도 예약을 유지한다. Ollama는 호출 횟수 한도만 적용한다. 사용량은 각 DB 볼륨에 보존되며 다른 배포와 합산되지 않는다.
- 예약액은 운영자가 정하는 추정치다. **실제 청구액 상한은 공급자 계정에서도 별도로 설정한다.** 모델별 최대 요금과 입력·출력 길이를 고려해 예약액을 정한다. 응답 상한은 64 KiB, 요청 문장은 최대 4 KiB다.
- 429·503에서는 자동 조사와 Light가 휴리스틱을 사용한다. 수동 조사 API는 한도 초과 429와 공급자 오류 503을 반환한다. Light 권고는 보고 저장 이후 백그라운드에서 작성한다. 작성 도중 재시작하면 권고가 비어 있을 수 있다.

## 오전 6시와 오후 6시

[정기 검토기](../ryuzaki/reviews.py)는 한국 시간 06:00과 18:00에 동작한다. 매 5분 경계에서 점검 시각과 등록 서비스의 변경 여부를 확인한다. 재시작 시 누락된 회차는 최신 기준으로 한 번만 보충한다. 등록 서비스, 버전이나 이미지, Ryuzaki 패키지 구성이 바뀌어도 추가 점검한다. 수동 실행은 현재 회차의 성공으로 기록한다.

1. Kira Task Force에서 이미 등록한 서비스의 버전과 상태를 읽고 Watari 제품 버전 및 Ryuzaki 컨테이너의 Python 패키지 목록을 로컬에 저장한다. 누락·만료된 이미지 정보는 Runtime의 버전 API에서 재조회한다.
2. CISA의 [공식 KEV 배포본](https://github.com/cisagov/kev-data)을 가져온다. 첫 실행은 기준 목록을 만들고 이후 추가·변경·삭제된 CVE ID만 차이로 저장한다. 이전보다 오래된 목록과 누락·중복이 있는 응답은 거절한다.
3. 변경 수, 확인되지 않은 버전 수, 서비스 이상 수, 우선순위를 Light 전용 검토함에 전달한다. 전송 실패 시 같은 검토 ID로 재시도한다. 자료 조회 실패 시 성공 기준은 그대로 두고 다음 주기에 재시도한다. 전달을 완료한 검토는 최근 180개를 기준으로 정리하며 실패 기록은 최대 100개다.
4. **해석 범위**는 알려진 악용 사례 목록의 변화와 자산 상태 확인이다. KEV는 모든 CVE를 포함하지 않는다. CVE와 개별 패키지의 영향 버전을 자동 대조하거나 호스트 전체를 검사하지 않는다. 목록 변화만으로 침입이나 취약 여부를 확정하지 않는다.

## 운영자 조회

| 서비스 | 경로 | 결과 |
|---|---|---|
| Ryuzaki 8102 | POST /security-reviews/run | 즉시 검토, 동시 실행은 409 |
| Ryuzaki 8102 | GET /security-reviews | 최근 100건, 활성 여부, 성공·실패 및 전달 상태 |
| Ryuzaki 8102 | GET /security-reviews/{review_id} | 로컬 구성과 변경된 공개 CVE ID |
| Light 8101 | GET /security-reviews | 집계와 Light 권고 |
| Light 8101 | GET /cases/{case_id}/advice | 보고별 권고와 모델, 생성 시각 |
| 각 서비스 | GET /llm/usage | 모델명, KST 일자, 호출 및 예약 금액. 금액 단위는 백만분의 1달러 |

각 관리자 토큰을 사용한다. Light에서는 [운영 화면](http://127.0.0.1:8101/ui)의 Security reviews, Case advice, LLM usage로 조회할 수 있다. 검토 수신용 POST /security-reviews는 Ryuzaki Agent 전용이다. Light 검토함은 사건과 분리되어 있어 자동 명령 대상이 없다.

[공급자 구현](../watari_common/llm.py) · [Light 권고](../light/advice.py) · [공급자 모의 시험](../tests/test_llm.py) · [시각과 장애 시험](../tests/test_reviews.py)
