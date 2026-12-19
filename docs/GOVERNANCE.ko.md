# Watari 0.0.1 · 집행 권한 분리 운영 가이드

신규 설치는 [두 서비스와 선택 실행](OPTIONAL-SERVICES.ko.md)을 따른다. 아래 [기존 Compose](../compose.legacy.yaml)는 네 서비스를 유지한다. [추가 구성](../compose.governance.yaml)을 함께 사용하면 같은 PC에 Mikami와 Matsuda가 추가된다. 두 구성의 서비스 이름과 기존 DB 볼륨은 같다. 동시에 두 구성을 실행하지 않는다.

## 적용과 이전

1. 기존 환경이라면 Light의 미결 승인과 결과 미확인 명령을 먼저 정리한다. 이전 구성에서 만든 조치는 새 확인집행 경로로 자동 이관하지 않는다. 기존 DB와 설정을 백업한다. 이전 구성을 내릴 때 볼륨은 유지한다.
2. 신규 설치에서만 `cp .env.example .env`로 시작한다. 기존 설치는 [.env.example](../.env.example)의 추가 키만 기존 파일에 반영한다. 서비스 토큰과 서명 키마다 서로 다른 32자 이상의 난수를 사용한다. 기존 LIGHT_SIGNING_KEY는 기본 파일 보간에 필요하다. 분리 모드에서 Runtime은 MIKAMI_SIGNING_KEY만 검증한다.
3. 웹 로그인은 각 서비스의 ADMIN_TOKEN과 사용자명 admin을 사용한다. 운영 환경에서는 WATARI_MIKAMI_WEB_ADMINS, WATARI_MATSUDA_WEB_ADMINS에 계정별 JSON을 설정한다. 읽기 전용 API 토큰은 MIKAMI_VIEWER_TOKEN, MATSUDA_VIEWER_TOKEN을 별도 지정할 수 있다.
4. 저장소 루트에서 다음 명령으로 구성을 검증하고 실행한다. 로컬 관리망에서만 사용한다.

```sh
mkdir -p managed-configs models
docker compose -f compose.legacy.yaml -f compose.governance.yaml config --quiet
docker compose -f compose.legacy.yaml -f compose.governance.yaml up -d --build
docker compose -f compose.legacy.yaml -f compose.governance.yaml ps
```

종료 시에도 동일한 두 파일을 지정한다. 운영 데이터에는 볼륨 삭제 옵션을 사용하지 않는다. 분리 모드에서 기본 모드로 되돌리면 Light의 기존 직접 승인 경로가 복원되므로 미결 명령과 감독 상태 확인 및 별도 관리자 검토가 필요하다. 두 모드 사이의 DB 자동 역이관은 제공하지 않는다.

| 화면 | 담당 |
|---|---|
| [Core](http://127.0.0.1:8100/ui) | 등록, 일반 운영, 연결 |
| [Light](http://127.0.0.1:8101/ui) | 사건과 조치 제안, 자율 관측 기록 |
| [Mikami](http://127.0.0.1:8103/ui) | 검토함, 보완·거절·승인, 별도 집행과 대조 |
| [Matsuda](http://127.0.0.1:8104/ui) | 감독 사건, 근거 대조, 재평가, 복권 |

## 보고에서 확인집행까지

- Ryuzaki의 보고가 들어오면 [Light](../light/governance.py)는 사건을 기록한다. high 또는 critical은 해당 등록 대상의 상태와 health를 한 번 더 읽는다. 자율 명령은 observe로 고정한다. 모델 판단이나 심각도만으로 컨테이너 상태를 바꾸지 않는다.
- [Runtime](../runtime_controller/authority.py)은 원장의 명령 ID, 대상, 등록 버전, 권한 세대, 기한과 Matsuda의 접수 결과를 대조한다. 감독 서비스가 응답하지 않으면 자율 요청을 보류한다. 보류된 명령은 복권 후에도 자동 재전송하지 않는다.
- Light에서 제안하면 같은 action_id로 Mikami에 검토를 접수한다. 실패하면 DELIVERY_PENDING을 확인하고 Light에서 같은 제안을 다시 전달한다. 다른 조치 ID를 만들어 같은 집행을 중복 의뢰하지 않는다.
- [Mikami](../mikami/service.py)는 근거와 범위를 고정한다. 보완과 거절은 해당 검토를 끝낸다. 보완 요청은 검토 이력에 남고 담당자가 새 근거와 함께 다시 제안한다. 승인과 실행은 별도 조작이다. 승인 기한은 정책에 따라 1~300초다. 대상, 정책 또는 영향 목록이 바뀌면 새 제안이 필요하다.
- DISPATCHING에서 응답이 끊기면 원장 대조를 사용한다. 명령이 발견되지 않아도 집행을 자동 반복하지 않는다. synced가 0인 결정은 대조로 Light 기록을 다시 동기화한다. UNKNOWN은 운영자가 실제 상태와 원장을 확인해야 한다.

## 보수적 감독

Matsuda의 [감독 API](matsuda/API.md)는 Runtime이 접수한 자율 관측과 독립된 모니터 및 운영 점검 근거를 연결한다. 두 근거 제공자는 서로 다른 자격 증명으로 자료를 제출한다. 운영자가 검토를 요청하면 정책이 판단한다. 근거의 사실성 및 원천 독립성 확인은 자료 제공자의 책임이다. 외부 증거 수집기는 포함되지 않는다.

1. 원천이 같은 자료는 중복 집계하지 않는다. 단발성 또는 상충하는 자료만으로 정지하지 않는다.
2. 명령 원장이 일치하고 두 출처에서 각각 최근 300초 내의 중대한 영향, 인과관계, 정책 위반을 확인해야 제한을 요청한다. 300초는 개발용 자료 유효 기간이며 실측 보정 전이다.
3. 제한 시각 이후 **양쪽이 새로 제출한 자료**에서 더 가벼운 조치로 부족하다는 평가가 일치해야 최종 정지를 요청한다. 초기 근거를 다시 검토하는 것만으로는 정지할 수 없다.
4. 제한과 정지는 Light의 신규 자율 관측에만 적용한다. Mikami와 영상 서비스는 유지한다. 관리자가 원인·시정·시험 참조를 제공하고 명시적으로 복권하면 권한 세대가 증가한다.

## 보존과 시험 범위

Mikami DB에는 reviews와 history, Matsuda DB에는 oversight, evidence, assessments가 있다. Runtime DB에 light_authority와 authority_history, Light DB에 review_context와 automatic_decisions가 추가된다. 백업 및 복원 검토는 여섯 볼륨 모두를 대상으로 한다. 기존 다이어그램은 논리 모델이다.

[권한과 경합 시험](../tests/test_governance.py) · [일회용 Docker 통합 시험](../tests/compose_smoke.py) · [CI](../.github/workflows/tests.yml)

실제 침입 판정 정확도, 기밀 영상의 단말 수신, 대규모 부하 및 장시간 운용은 별도 시험 대상이다. 운영 Docker 호스트나 사용 중인 영상 서비스를 통합 시험 대상으로 사용하지 않는다.
