# 프로젝트 지침

## 릴리즈

- "릴리즈 해" 요청 시 항상 다음 버전으로 올려 macOS(DMG)와 Windows(setup.exe)를 함께 릴리즈한다. 한 OS만 수정했어도 동일하다.
- 절차는 README.md 의 "릴리즈" 절을 따른다. DMG, setup.exe 와 각각의 `.sha256` 4개가 모두 올라간 뒤에만 릴리즈를 공개한다(draft → 공개).
- macOS 빌드는 macOS 에서만 가능하다. Windows 세션에서 릴리즈할 때는 아래 "Mac 세션 연동" 방식으로 Mac 에 빌드·업로드를 맡긴다.

### Mac 세션 연동 (Windows 세션에서 릴리즈할 때)

Mac 의 Claude 세션을 Remote Control 로 연결해 메시지로 작업을 지시한다. SSH 는 사용하지 않는다.

1. Windows 세션: `__version__` 을 다음 버전으로 올려 커밋·push 하고, `scripts\build_app.ps1` 로 빌드한 뒤 draft 릴리즈를 만들어 setup.exe 와 `.sha256` 을 올린다.
2. `ListAgents` 로 Mac 의 Remote Control 세션을 찾는다. 저장소 폴더(`/Users/gmdirect/dev/infx/media_duration_extender`)에서 열린 세션이어야 한다. 없거나 offline 이면 사용자에게 Mac 에서 해당 폴더로 세션을 열고 Remote Control 을 켜 달라고 요청한다.
3. `SendMessage` 로 Mac 세션에 다음을 요청한다.
   - 규칙: main 만 사용, 소스 수정·커밋·push 금지, 오류·충돌 시 중단 후 보고, 공개(`--draft=false`) 금지
   - `git status` 확인 후 `git pull`, HEAD 가 1번 커밋인지와 `__version__` 확인
   - `.venv`·`vendor/ffmpeg` 가 없으면 준비, `.venv/bin/pytest -q` 실행(실패 시 빌드 중단)
   - `scripts/build_app.sh` 빌드 후 `gh release upload v<버전> dist/*.dmg dist/*.dmg.sha256`
   - 회신 항목: HEAD 커밋, pytest 결과, DMG 파일명·크기·sha256, 업로드 결과, 릴리즈 자산 목록
4. 회신을 받으면 Windows 세션에서 `gh release view v<버전> --json assets` 로 4개 자산과 각 `.sha256` 내용이 GitHub digest 와 일치하는지 직접 확인한다. Mac 세션의 보고만으로 완료 처리하지 않는다.
5. 확인 후 Windows 세션에서 `gh release edit v<버전> --draft=false --latest` 로 공개하고, `releases/latest` 가 새 버전인지 확인한다.

## flova 원본과의 동기화 (릴리즈 전 필수 확인)

이 앱은 flova 저장소(`C:/dev/infx/flova`)의 `flova/app/media_duration_extender/` 를 독립 앱으로 옮긴 것이다. flova 쪽이 원본이며, 그쪽 변경은 이 앱에 이식해야 한다. **매우 중요한 규칙이므로 릴리즈 때마다 반드시 확인한다.**

### 이식 원칙

- flova 의 기능 변경은 빠짐없이 이식한다. 대응 관계는 `media_duration.py` → `src/mde/core.py`, `tool.py` → `src/mde/app.py`, `flova/nuke/batch/ffmpeg_converter.py` → `src/mde/ffmpeg_cmd.py` 이다.
- 이 앱은 사내(폐쇄망) 네트워크 드라이브와 flova 내부 모듈(`WorkPath`, `InfxPlatePath`, `ProjectTemplate`, `SGProjectCache` 등)에 접근할 수 없다. **폐쇄망 접근이 필요해 그대로 쓸 수 없는 기능은 빼지 말고, 필요한 값을 ShotGrid 에서 읽어 처리하는 방식으로 바꿔 이식한다.** (예: ORG 맞춤은 plate 폴더를 스캔하는 대신 ShotGrid 에서 샷의 프레임 범위·FPS 를 읽는다.)
- 이 저장소는 공개(public) 저장소다. ShotGrid script key 등 비밀값을 소스·빌드 산출물에 넣지 않는다. ShotGrid 접근은 사용자가 앱에서 자기 ShotGrid 계정으로 로그인한 연결만 사용한다(`src/mde/shotgrid.py`). 비밀번호·session token 은 디스크에 저장하지 않는다.
- ShotGrid 는 운영 인스턴스다. 이 앱은 읽기만 하고 쓰지 않는다.

### 릴리즈 전 확인 절차

"릴리즈 해" 요청을 받으면 버전을 올리기 전에 다음을 먼저 수행한다.

1. flova 저장소에서 마지막 이식 이후의 변경을 확인한다. 기준 커밋은 아래 "마지막 이식 기준" 이다.
   `git -C C:/dev/infx/flova log --oneline <기준 커밋>..HEAD -- flova/app/media_duration_extender flova/nuke/batch/ffmpeg_converter.py flova/utils/frame_padding.py flova/model/codec.py`
2. 변경이 있으면 diff 를 읽고 항목별로 "그대로 이식 / ShotGrid 방식으로 바꿔 이식 / 해당 없음(사유)" 을 분류해 사용자에게 보고한다. 이식하지 않고 넘어가는 항목이 있으면 사용자 확인을 받는다.
3. 이식을 마치고 테스트가 통과한 뒤에만 릴리즈 절차로 넘어간다. 이식이 끝나지 않았거나 문제가 있으면 릴리즈를 중단하고 보고한다.
4. 이식을 마치면 아래 "마지막 이식 기준" 의 커밋과 날짜를 갱신해 함께 커밋한다.

### 마지막 이식 기준

- flova 커밋: `cd5a9ea8` (2026-12-08, 시퀀스 출력 시작 번호 1001 이식, ORG 비교 창은 폐쇄망 스토리지가 필요해 제외하고 사전 안내로 대체 — 앱 1.3.2)
