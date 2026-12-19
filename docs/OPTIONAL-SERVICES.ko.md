# Watari 0.0.1 · 한 번 설치하고 필요한 서비스만 실행하기

**신규 설치**에서는 Watari Core와 Kira Task Force만 실행된다. 네 보안 서비스 코드는 같은 이미지에 들어 있다. 첫 활성화 때 각 컨테이너와 DB 볼륨을 만들며, 끌 때는 프로세스를 정지하고 데이터를 보존한다. Ringo·Misa·Eyes는 별도로 준비한 관리 대상이다.

**기존 설치**는 아래 전환 절차부터 읽는다. 실행 중인 기존 구성 위에서 기본 Compose를 바로 실행하지 않는다.

## 1. 새 PC에서 시작

단일 Linux 호스트, 로컬 Docker 엔진과 Compose v2를 사용한다. 저장소 루트에서 한 번 실행한다. 기존 `.env` 파일은 덮어쓰지 않는다.

```sh
mkdir -p managed-configs models data/optional
python3 - <<'PY'
import os, secrets
with open(".env", "x", opener=lambda p, f: os.open(p, f, 0o600)) as env:
    for key in ("RUNTIME_CORE_TOKEN", "CORE_ADMIN_TOKEN", "MISA_INGEST_TOKEN"):
        print(key, secrets.token_hex(32), sep="=", file=env)
PY
docker compose config --quiet
docker compose up -d --build
docker compose ps
```

[Core 로그인](http://127.0.0.1:8100/ui)에서 사용자명 `admin`과 호스트의 `.env`에 저장된 `CORE_ADMIN_TOKEN`을 입력한다. **시스템 설정 · 보안 서비스**로 이동한다. 조회자 계정이 필요하면 `CORE_VIEWER_TOKEN`에 별도 난수를 설정하고 Core를 다시 생성한다. 사용자명 `viewer`는 서비스 현황만 볼 수 있다. 관리자별 기록이 필요하면 `WATARI_CORE_WEB_ADMINS`에 사용자명과 32자 이상 비밀번호를 매핑한 JSON을 설정한다.

## 2. 실행과 중지

1. 필요한 역할을 선택한다. Mikami 또는 Matsuda를 켜면 Ryuzaki와 Light가 함께 선택된다. 선행 역할을 끄면 종속 역할도 해제된다.
2. 재기동이 필요한 경우에만 **Runtime 재시작 시 선택한 서비스 복원**을 켠다. 기본값은 꺼짐이다. 호스트 부팅 시 Compose 자체의 자동 시작은 별도 운영 설정이다.
3. **변경 내용 확인**에서 기동·중지 목록, 정기 조회, 외부 모델, 승인·격리 영향을 읽는다. **확인하고 적용**을 누른 뒤 실제 상태와 집행 권한을 대조한다. 중지 중에도 영상 서비스는 재시작하지 않는다.

| 켠 역할 | 가능한 업무 |
|---|---|
| 없음 | Core에서 영상 인스턴스·연결 관리. 선택 서비스 포트와 정기 조회가 모두 꺼진다. |
| Ryuzaki | 독립 규칙 감시, 조사와 정기 검토. Core에서 최근 보고 요약 조회 |
| Ryuzaki + Light | 사건 분석·대응 제안. 두 집행 경로 모두 잠김 |
| 위 두 역할 + Mikami | 관리자 검토·승인 후 별도 확인집행 |
| 위 두 역할 + Matsuda | 감독·권한 세대 확인을 통과한 읽기 전용 자율 관측 |
| 네 역할 전체 | 확인집행과 감독받는 자율 관측을 각각 사용 |

실행 시 Light는 8101, Ryuzaki는 8102, Mikami는 8103, Matsuda는 8104를 호스트 루프백에 연다. Ryuzaki는 API와 Core 요약을 제공하고 다른 세 역할은 `/ui`를 제공한다. Runtime은 호스트에 포트를 공개하지 않는다. `docker compose ps`는 필수 두 서비스만 표시한다. 실제 선택 상태는 Core 화면에서 확인한다.

역할별 키는 첫 기동 때 Runtime 볼륨의 `/data/optional-keys`에 생성된다. 예를 들어 호스트 관리자는 다음 명령으로 Mikami 로그인 비밀번호를 **비공개 터미널에서만** 확인할 수 있다. 다른 역할은 파일명의 역할 부분만 바꾼다. 키를 로그나 이슈에 남기지 않는다.

```sh
docker compose exec -T kira-task-force cat /data/optional-keys/MIKAMI_ADMIN_TOKEN
```

## 3. 감시 설정과 권한

- Ryuzaki가 실행 중이면 기본적으로 한국 시간 06시와 18시에 공개 CISA KEV와 등록된 자산 정보를 검토한다. 시작 시 최근 누락 회차를 보충할 수 있다. 전체 CVE 검사나 호스트 침투 시험을 수행하지 않는다. 자동 조회를 끄려면 최초 기동 전에 `.env`에 `RYUZAKI_SCHEDULED_REVIEWS=0`을 추가한다.
- 모델은 기본적으로 사용하지 않는다. 역할을 끄고 `data/optional/ryuzaki.json` 또는 `light.json`에 [모델 설정](LLM-AND-REVIEWS.ko.md)을 문자열 값으로 지정한 다음 다시 켠다. 예를 들어 `{"RYUZAKI_SCHEDULED_REVIEWS":"0","RYUZAKI_LLM_PROVIDER":"heuristic"}`로 예약 조회를 끌 수 있다. 역할 파일이 환경 기본값에 우선한다. 파일 권한은 0600으로 유지한다. 허용 키는 [실행 명세](../runtime_controller/optional_docker.py)의 `settings`를 따른다. 영상과 Misa 분석 결과는 감시 역할에 마운트하지 않는다.
- Light가 꺼진 동안 생성한 보고는 로컬 검토용이다. 규칙·Agent 각각 최근 10,000건, 성공한 정기 검토는 최근 180건을 기준으로 보관한다. Light 장애 중에는 미전송 기록을 유지하고, 5분이 지났거나 마지막 활성화보다 오래된 보고는 검토용으로 돌린다. 과거 제안의 Mikami 전달은 Light에서 명시적으로 요청한다.
- Mikami를 끄면 격리·연결 차단·격리 해제가 잠긴다. 기존 격리는 남는다. 해제하려면 Mikami와 선행 역할을 복원하고 별도로 승인·집행한다. 해제 이후 기동도 별도 요청이다. Matsuda 중지·장애 시 자율 관측은 거절된다. 재기동해도 권한 제한이나 정지는 유지된다. [감독 정책](GOVERNANCE.ko.md)을 따른다.

## 4. 장애 대응과 API

Core의 `GET /system/services`로 설정 세대, 목표 역할, 실제 상태, 활성 권한, 최근 감사 기록을 확인한다. 관리자만 `POST /system/services/plan`에 `revision`, `enabled`, `restore`를 보내고, 같은 본문에 새 `request_id`와 반환된 `confirmation`을 붙여 `POST /system/services/apply`를 호출한다. 요청자는 인증된 Core가 채운다. 응답 유실 시 같은 요청을 다시 보낸다. 409 응답은 새로고침 후 재검토한다.

**복구 대기**가 표시되면 포트 충돌, 역할 설정 파일, 컨테이너 ID·네트워크, 명령 원장과 Mikami 집행 상태를 확인한다. 도중에 실패한 새 역할은 역순으로 중지한다. 복구 중인 변경이나 외부 호출 설정 변경에는 자동 복원을 보류한다. 미결 명령은 원장과 실제 결과를 먼저 대조한다. 호스트에서 임의로 컨테이너를 시작하거나 기존 토큰으로 직접 집행하지 않는다.

## 5. 기존 4개·6개 서비스에서 전환

**오프라인 점검과 관리자 확인을 거친 전환**을 지원한다. 운영 DB 덮어쓰기, 운영 중 자동 전환과 자동 복원은 제공하지 않는다.

1. 기존 Compose 프로젝트 이름과 볼륨, 이미지 ID, 실행 역할, 연결·격리 목록을 기록한다. `.env`, `managed-configs`, 모델과 키 파일은 접근이 제한된 별도 저장소에 백업한다. 변경을 동결한다. 4개 구성에서는 Light의 미결 직접 승인을 정리한다. 6개 구성에서는 Mikami의 집행 중 명령과 Matsuda의 미확인 권한 변경을 대조한다.
2. 이전 구성에 맞게 아래 두 블록 중 하나를 선택한다. 프로젝트명이 다르면 `COMPOSE_PROJECT_NAME`을 원래 값으로 지정한다. **볼륨 삭제 옵션을 쓰지 않는다.**

```sh
export COMPOSE_PROJECT_NAME=watari
mode=classic
old=compose.legacy.yaml
```

```sh
export COMPOSE_PROJECT_NAME=watari
mode=governed
old=compose.legacy.yaml:compose.governance.yaml
```

3. 다음 단계를 순서대로 실행한다. 한 단계라도 실패하면 중단한다. 백업 대상은 새 디렉터리여야 한다. 도구는 로컬 표준 이름의 볼륨만 읽으며, 사용 중인 볼륨·누락된 DB·미결 명령·무결성 오류를 거부한다. 백업에는 민감한 데이터가 포함된다.

```sh
docker compose build kira-task-force
COMPOSE_FILE="$old" docker compose down
mkdir -p data/checks
backup="data/checks/$mode-$(date +%Y%m%d-%H%M%S)"
bash scripts/transition.sh "$mode" snapshot "$backup"
docker compose up -d --no-build
```

4. 영상 인스턴스 ID·연결·격리와 권한 세대를 확인한다. 복제 환경에서 복원을 시험한다. 새 제어 경로는 처음에 두 역할만 활성화한다. 기존 환경에 맞춰 Ryuzaki·Light 또는 네 역할 전체를 화면에서 확인 후 켠다. 기존 역할별 계정·모델 설정은 별도 적용한다. 4개 구성에서 확인집행이 필요하면 Mikami를 함께 준비한다. 새 구성은 Light 직접 서명을 허용하지 않는다.
5. 되돌릴 때는 신규 명령을 막고 필수 서비스를 내린 뒤 다음 대조를 수행한다. 기존 DB의 등록·연결·명령·격리·보고·승인·감독 기록과 권한 세대 차이가 있으면 수동 대조가 끝날 때까지 중지한다. 새로 생성된 역할의 원장도 별도로 확인한다.

```sh
docker compose down
bash scripts/transition.sh "$mode" compare "$backup"
```

대조 성공과 관리자 확인 후에만 기존 이미지와 환경을 준비하여 `COMPOSE_FILE="$old" docker compose up -d --no-build`로 복귀한다. 4개 구성은 Light 직접 승인 경로가 다시 열린다. 손상된 DB는 별도 경로에서 [백업 도구](../watari_common/backup.py)의 `restore-test`로 검증한다. 운영 원장과 복구본을 자동으로 합치거나 미결 명령을 재실행하지 않는다.

## 6. 검증 근거

[작업 계획서](OPTIONAL-SERVICES-PLAN.ko.md)의 인수 항목에 대응하는 [권한·연결·예약·복구 시험](../tests/test_optional_services.py), [DB 전환 시험](../tests/test_transition.py), [실제 Compose 전환·복귀](../tests/transition_smoke.sh), [선택 실행과 자원 측정](../tests/optional_smoke.py)을 [GitHub Actions](../.github/workflows/tests.yml)에서 실행한다. 2개·6개 구성의 Docker 통계는 같은 작업 로그에 기록된다. 합성 입력을 사용하는 개발 검증이며 실제 고객 DB, USB 카메라, 유료 외부 모델 호출은 포함하지 않는다.
