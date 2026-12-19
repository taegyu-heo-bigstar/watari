# 로컬 서비스 탐색 · Watari Discovery v1

## 등록 절차

[기본 설치](OPTIONAL-SERVICES.ko.md)의 필수 키를 준비한다. [Ringo](https://github.com/taegyu-heo-bigstar/ringo/blob/dev/docs/DISCOVERY.ko.md)와 [Misa](https://github.com/taegyu-heo-bigstar/misa/blob/dev/docs/DISCOVERY.ko.md)에서 탐색을 켠다. Watari 루트에서 실행한다.

```bash
scripts/discovery-compose.sh up -d --build
```

1. [Core 관리자 화면](http://127.0.0.1:8100/ui)의 **로컬 서비스 탐색 → Ringo · Misa · Eyes 찾기**를 누른다. 관리자만 `POST /system/discovery`를 호출할 수 있다.
2. Core는 UDP 응답을 Runtime이 Docker 내부망에서 확인한 주소, 관리 라벨, 서비스 ID·종류 및 재시작 정책과 대조한다. 이미 등록 이력이 있거나 중복·불일치·관리 대상 외·지원하지 않는 규격이면 신규 등록 버튼을 표시하지 않는다. 독립 Misa GUI는 관리 대상에서 제외한다.
3. 아직 실행하지 못한 관리형 Misa는 별도 경로로 찾는다. 내부망에 연결하도록 생성했고 `watari.discovery=1`, `watari.managed=true`, `watari.service_type=misa`인 최초 `created` 상태만 해당한다. **Docker에서 생성됨 · 시작 전**은 UDP 응답이나 호환성 확인을 의미하지 않는다.
4. **등록 내용 확인**을 누른 뒤 호스트의 `docker inspect` 결과와 전체 Docker ID를 비교한다. 기존 등록 명령을 실행하고 확인창에서 승인해야 등록한다. 등록과 영상 연결은 각각 별도 작업이다. 기존 수동 등록도 가능하다.
5. 전용망에는 Core만 추가된다. Core HTTP는 관리망 주소에만 바인딩한다. Docker 소켓은 계속 Kira Task Force만 보유한다. 선택 보안 서비스와 상관없이 탐색할 수 있다.

## 네트워크와 신뢰 범위

같은 PC의 Linux Docker Engine과 Docker Compose 2.36 이상을 사용한다. 기본 실행에서는 탐색을 끈다. `scripts/discovery-compose.sh`가 내부 브리지 `watari-media`를 준비하고, 같은 이름의 외부 연결망이나 다른 드라이버가 있으면 중단한다. 네트워크는 여러 프로젝트가 공유하므로 종료 시 삭제하지 않는다. 탐색 전용 설정을 적용한 컨테이너에서만 `wtmedia0` 인터페이스를 사용한다. Docker의 포트 게시 설정에 UDP 포트를 추가하지 않는다.

- 화면에서 탐색을 누르면 동일한 임의 요청 ID로 두 번 질의한다. 응답 대기 시간은 각 450ms다. 응답은 요청한 주소와 포트에만 보낸다. 다른 서브넷의 응답, 오래된 요청 ID, 예상 밖의 필드나 512바이트 초과 패킷은 무시한다.
- 이 프로토콜은 실행 중인 서비스의 자기 신고를 전달한다. **응답은 신원 증명이나 영상 재생 보장이 아니다.** 표시 이름에 주소나 비밀 정보를 넣지 않는다. 영상, 키, 비밀번호, 토큰과 접속 URL은 UDP로 보내지 않는다. 전용망에는 신뢰하는 컨테이너만 연결한다. 내부 RTSP와 Eyes HTTP는 평문이다.
- 탐색 ID는 영문자로 시작하는 1~63자의 영문·숫자·하이픈으로 정한다. 대소문자만 다른 ID도 중복으로 취급한다. 표시 이름은 인쇄 가능한 48자 이내다. 이름과 ID는 서로 다른 항목이다.
- `WATARI_DISCOVERY=0`을 지정하고 같은 명령으로 다시 기동하면 탐색 송수신을 끈다. 미디어망과 RTSP 설정은 유지된다. 독립 실행으로 완전히 돌아가려면 같은 스크립트로 기존 구성을 내리고 기본 Compose로 다시 기동한다. 등록된 컨테이너를 재생성하기 전에 Watari에서 기존 Docker ID와 연결·격리 상태를 대조한다.

## 통신 규격

IPv4 UDP 45871에서 서브넷 브로드캐스트 요청을 수신하고 같은 포트에서 요청자의 임시 포트로 유니캐스트 응답을 보낸다. 각 패킷은 UTF-8 JSON 하나이며 모든 값은 문자열이다. 요청마다 무작위 128비트 값을 32자 소문자 16진수로 생성한다. 다음은 형식 예시다.

```json
{"protocol":"watari.discovery/1","kind":"query","target":"ringo","nonce":"00112233445566778899aabbccddeeff"}
```

```json
{"protocol":"watari.discovery/1","kind":"offer","nonce":"00112233445566778899aabbccddeeff","role":"ringo","id":"ringo-01","name":"현관","version":"0.0.1","contract":"1","status":"running"}
```

`target`은 `ringo`, `misa`, `eyes`, `all` 중 하나다. Ringo와 Misa의 `contract`는 `ringo.rtsp`, Eyes는 `misa.eyes-http` 규격을 가리킨다. 제품 버전과 탐색 규격은 별도 관리한다. 등록 후에는 [기존 버전 대조 절차](VERSIONING.md)를 사용한다. 인증과 호환성 검증은 UDP 응답만으로 완료할 수 없다.

세 저장소는 독립 설치를 위해 동일한 표준 라이브러리 모듈을 각각 포함한다. 규격 변경 시 세 구현과 각 저장소의 탐색 테스트를 함께 검토한다. CI에서는 [격리된 Docker 시험](../tests/discovery_smoke.py)으로 유니캐스트 응답과 시작 전 후보가 실제 등록 없이 표시되는지 검사한다.
