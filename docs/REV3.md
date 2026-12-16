# Rev. 3 — 역할 재편 및 이전 안내

제품 버전 v0.0.1 Development Preview, 2026-12-15.

## 결정
- Watari = Core(관리) + Runtime(권한 제한 Docker 실행). 물리 컨테이너 분리 유지.
- Ryuzaki = RuleDetector + Investigator(휴리스틱/선택적 로컬 LLM). 30초/60초 작업 완료 후 대기하는 두 루프, 규칙 탐지 영속 큐.
- Light = 사건/승인/보안 집행 요청. Core 미경유, 기존 격리 우선 유지.
- Core에서 규칙 감시 및 보고 토큰 제거. 읽기 전용 운영 상태 조회는 유지.
- 기존 세 프로젝트 관리 방식과 버전 유지; Ringo/Misa 수정 불필요. 통합 배포/컨테이너 생성 기능은 이번 변경 범위 밖.

## 이전 절차
기존 운영 환경에서는 중단 시간을 확보하고 기존 DB와 설정/환경변수를 백업한다. 새 서비스 이름으로 변경되므로 기존 컨테이너를 중복 실행하지 않는다. 기존 Compose 버전에서 `docker compose down` (절대 -v 옵션 사용하지 않음)으로 관리 서비스만 내린 뒤 업데이트한다. 새 `LIGHT_RYUZAKI_RULE_TOKEN`을 별도 난수 32자 이상으로 설정하고, `LIGHT_CORE_TOKEN`은 더 이상 사용하지 않는다. `RUNTIME_URL`을 명시적으로 override한 환경은 `http://kira-task-force:8000`으로 변경한다. 기존 core-db/runtime-db/light-db 볼륨 및 서비스 포트는 유지된다. 새 ryuzaki-db 볼륨 생성. 이전 Core의 pending_reports 테이블은 삭제하지 않지만 새 규칙 탐지기가 자동으로 읽지 않는다. 이전 미전달 보고의 수동 검토 및 보존이 필요하며 자동 마이그레이션은 구현하지 않았다. 기존 Light 보고 출처는 이력 보존을 위해 그대로 둔다. `docker compose up -d --build` 이후 API health와 등록/격리 상태 확인.

## 권한
Runtime API의 기존 core/light/ryuzaki 인증 역할은 유지. Light 보고 토큰은 ryuzaki_rule 및 ryuzaki_agent로 각각 인증. Ryuzaki의 새 관리자 규칙 검사 경로 POST /monitor/poll, 기존 POST /investigate/{sid} 유지. Core의 POST /monitor/poll 제거. 규칙 보고는 오류 시 큐에 남으며 한 번에 최대 50개씩 각 flush에서 재시도한다. 큐 보존/정리 정책 및 기존 보고 이관은 미구현. LLM 실물 시험은 아직 별도 필요.

## 검증
[통합 시험](../tests/test_integration.py), [Compose 시험](../tests/compose_smoke.py), [GitHub Actions](https://github.com/taegyu-heo-bigstar/watari/actions). 설계 목표와 구현 상태는 구분한다.

## 실행 계층 명칭 변경

최종 서비스명은 `kira-task-force`이다. 기존 `watari-runtime`을 사용 중인 환경에서는 구버전 Compose로 서비스를 내리고 볼륨을 보존한 다음 새 버전으로 배포한다. 명시적 RUNTIME_URL은 `http://kira-task-force:8000`으로 변경한다. 내부 Python 패키지 `runtime_controller`, 환경변수 RUNTIME_* 및 runtime-db 볼륨/DB 파일은 기술적 호환성 및 데이터 보존을 위해 그대로 유지한다. `watari-core`, `ryuzaki`, `light`의 이름과 권한은 변경하지 않는다.

Light DB 스키마 v2 도입 후 v3로 확장됨. 주요 기록은 다음과 같다. cases/reports/death_note, 기본 사인 heart_attack, 기존 데이터 원자적 마이그레이션 및 API 호환 별칭. [상세 기록 정책](light/DEATH_NOTE.md).
