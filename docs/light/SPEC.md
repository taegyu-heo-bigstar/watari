# Light · 사건 관리와 자율집행 전환

[구현](README.md) · [API](API.md) · [다이어그램](DIAGRAMS.md) · [저장 정책](DEATH_NOTE.md)

## 현재 기능과 요구사항

| ID | 기능과 입력 | 처리 | 검증 기준 |
|---|---|---|---|
| LG-01 | 인증된 규칙·조사 보고 | event_id와 출처 포함 지문 검사, 동일 등록 대상의 열린 사건에 결합 | 동일 보고 재전송 시 case_id 유지. 내용 충돌은 409 |
| LG-02 | 관리자 조치 제안 | 대상 등록, 정책, 격리 상태, 관련 Misa와 네트워크 범위를 저장 | 공유 Eyes의 소비자가 바뀌면 재승인 전 집행 불가 |
| LG-03 | 승인 및 실행 | 정책 스냅샷과 현재 정책을 대조하고 명시적으로 승인한 조치만 전송 | 승인 전 실행, 정책 변경, 기한 만료 시 신규 전송 0회 |
| LG-04 | 격리 해제와 종결 | 복구 검토, 대상 ID와 격리·미결 상태 확인, 종결자와 사유 기록 | 격리 해제만으로 대상이 시작되거나 사건이 종결되지 않음 |

## 현행 화면과 저장 경계

Light의 `/ui`에서 Cases → Case detail → Propose containment or release → Death Note record 순으로 검토한다. Approve와 Execute approved action은 별도 작업이다. Policies는 현재 정책을 읽고 New policy는 새 버전을 추가한다. Close reviewed case는 복구 검토 상태와 사유가 필요하다. 오래된 화면에서 409를 받으면 사본과 현재 정책을 재조회한다.

사건과 정책은 Light DB, 실제 명령과 격리는 Runtime DB가 소유한다. 503 이후 고정된 command_id로 결과를 조회한다. 원장과 대조하기 전에는 성공으로 표시하지 않는다. 근거는 [정책·종결 시험](../../tests/test_operational_improvements.py)과 [전체 서비스 시험](../../tests/compose_smoke.py)에 있다.

## 선택 구성의 구현

[집행 분리 구성](../GOVERNANCE.ko.md)에서는 Light의 승인·집행 경로가 403을 반환한다. [자동 관측 및 배정 코드](../../light/governance.py)는 high와 critical 보고를 읽기 전용 조사로 연결한다. 운영자는 /autonomy에서 내역을 조회하고 /death-note/{aid}/forward로 미전달 검토를 다시 전송할 수 있다.

## 자율집행 목표 설계

정책 평가기는 허용 동작, 적용 대상, 영향 범위, 유효 기한과 복구 가능성을 입력받는다. 자동 허용 목록에 없는 조치는 [Mikami](../mikami/README.md)에 넘긴다. 현재 Runtime의 세 보안 조치는 모두 건별 확인 대상으로 유지한다. 새 자율 대상은 기록, 알림, 추가 조사처럼 영향이 제한된 작업부터 검증한다.

계획 화면 LG-UI-A는 결정 사유, 정책 버전, 권한 세대, 대체 경로, [Matsuda](../matsuda/README.md)의 감독 상태와 실행 결과를 표시한다. 감독 상태가 불명확하면 자율 전송을 보류한다. 권한을 자체 수정하는 버튼은 제공하지 않는다. 기록 전용 시뮬레이션에서 승인 범위 밖 의뢰가 0건이어야 한다.
