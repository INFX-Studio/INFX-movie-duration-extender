# INFX Movie Duration Extender

영상(MOV, MP4) 또는 이미지 시퀀스(PNG, JPG)의 **마지막 프레임을 유지(hold)한 채 전체 길이를 목표 시간까지 늘리고, 필요하면 해상도도 함께 바꿔 주는** macOS / Windows 앱입니다.
ShotGrid 에 로그인하면 샷의 ORG 플레이트 프레임 수·FPS 에 맞춰 출력할 수도 있습니다.
ffmpeg 가 내장되어 있어 별도 설치 없이 바로 사용할 수 있습니다.

- 대상: macOS 26 이상 Apple Silicon(arm64), Windows 10 / 11 (x64)
- 입력: `.mov`, `.mp4`, `.png` / `.jpg` 이미지 시퀀스(폴더 또는 파일 하나)
- 출력: ProRes 422 HQ MOV, H.264 MP4, PNG 시퀀스, JPG 시퀀스 (같은 포맷으로 출력하면 원본 코덱 유지)
- 라이선스: GPL v3 ([LICENSE](LICENSE))

## 설치

### macOS

1. [Releases](https://github.com/INFX-Studio/INFX-movie-duration-extender/releases/latest) 에서 `INFX-Movie-Duration-Extender-<버전>-arm64.dmg` 를 내려받습니다.
2. DMG 를 열고 앱을 `Applications` 폴더로 끌어다 놓습니다.
   - DMG 안이나 다운로드 폴더 등 다른 위치에서 바로 실행해도 됩니다. 앱이 스스로 `/Applications`(쓰기 권한이 없으면 `~/Applications`)에 복사한 뒤 그 위치에서 다시 실행합니다. 별도 안내창은 표시하지 않으며, 설치 위치는 로그(`~/Library/Logs/INFX Movie Duration Extender/app.log`)에 남깁니다.
3. 처음 실행할 때 "확인되지 않은 개발자" 경고가 나오면 **시스템 설정 → 개인정보 보호 및 보안 → 그래도 열기** 를 한 번 눌러 주세요.
   - 또는 터미널에서 다음 명령을 실행해 주세요.

     ```bash
     xattr -dr com.apple.quarantine "/Applications/INFX Movie Duration Extender.app"
     ```

앱은 Apple Developer ID 로 서명·공증되어 있지 않습니다(ad-hoc 서명). 이 경고는 첫 실행 때 한 번만 나옵니다.

응용 프로그램 폴더에서 실행되면 Spotlight 로 같은 앱의 다른 사본을 찾아, 현재 버전 이하인 사본을 휴지통으로 옮깁니다. 안내창 없이 옮긴 경로를 로그에 남깁니다. 마운트된 DMG(`/Volumes`), 휴지통 안의 사본, 현재보다 높은 버전은 그대로 둡니다. 영구 삭제는 하지 않으므로 필요하면 휴지통에서 되살릴 수 있습니다.

### Windows

1. [Releases](https://github.com/INFX-Studio/INFX-movie-duration-extender/releases/latest) 에서 `INFX-Movie-Duration-Extender-<버전>-win64-setup.exe` 를 내려받습니다.
2. 설치 파일을 실행합니다. "Windows의 PC 보호" 경고가 나오면 **추가 정보 → 실행** 을 눌러 주세요.
3. 설치가 끝나면 시작 메뉴의 **INFX Movie Duration Extender** 로 실행합니다.

- 관리자 권한 없이 현재 사용자 계정에 설치됩니다. 기본 위치는 `%LOCALAPPDATA%\Programs\INFX Movie Duration Extender` 입니다.
- 제거는 **설정 → 앱 → 설치된 앱** 에서 할 수 있습니다.
- 설치 파일과 실행 파일은 코드 서명되어 있지 않습니다.

## 자동 업데이트

- 앱을 실행하면 GitHub Releases 의 최신 버전을 확인합니다. 새 버전이 있으면 내려받아 설치한 뒤 앱을 다시 시작합니다.
- 다운로드한 파일(macOS 는 DMG, Windows 는 설치 파일)은 릴리즈에 함께 올라간 `.sha256` 파일로 무결성을 확인합니다.
- HTTPS 인증서는 앱에 포함된 `certifi` CA 목록으로 확인합니다. 시스템에 Homebrew 등 별도 도구가 없어도 동작합니다.
- macOS 에서는 실행 위치와 상관없이 동작합니다. 앱이 `/Applications` 또는 `~/Applications` 바로 아래에 있으면 그 앱을, 아니면 `/Applications`(쓰기 권한이 없으면 `~/Applications`)의 앱을 새 버전으로 교체합니다.
- 창 오른쪽 아래의 **업데이트 확인** 버튼으로 직접 확인할 수 있습니다. macOS 에서는 앱 이름 메뉴의 **업데이트 확인…** 도 같은 동작을 합니다. 새 버전이 있으면 바로 업데이트를 진행하고, 최신이면 현재 버전을 알려 줍니다. 변환 작업 중에는 버튼이 비활성화되므로 작업이 끝난 뒤 다시 시도해 주세요.
- 시작 시 자동 확인이 실패하면 로그만 남기지만, **업데이트 확인** 으로 확인할 때는 실패 원인을 메시지 창으로 보여 줍니다.
- Windows 에서는 앱이 종료된 뒤 새 버전 설치 파일을 화면 없이 실행해 설치된 폴더에 덮어 설치합니다.
- 네트워크에 연결되어 있지 않으면 확인을 건너뛰고 현재 버전으로 실행됩니다.
- 업데이트 확인은 서버로 정보를 보내지 않고 GitHub API 조회(GET)만 수행합니다.

## 사용 방법

1. **파일 추가 / 폴더 추가** 버튼 또는 드래그 앤 드롭으로 입력을 추가합니다.
   - 이미 목록에 있는 파일을 다시 추가하면 **중복도 추가 / 중복 제외** 중에서 고릅니다. 같은 원본을 서로 다른 길이·사이즈로 뽑을 때 중복도 추가를 사용합니다.
2. 목록에서 행을 선택하면 오른쪽에 설정 패널이 열립니다. `Ctrl`/`Shift`+클릭이나 **전체 선택** 으로 여러 항목을 함께 바꿀 수 있습니다. 값이 서로 다른 칸은 '여러 값'으로 표시되고, 바꾼 칸만 선택한 모든 항목에 적용됩니다.
3. **길이**: 목표 길이(초)를 입력합니다. 상단 **전체 목표 길이(초)** 를 **선택 항목에 적용** 할 수도 있습니다. 사이즈만 바꾸려면 **원본 길이로** 를 누릅니다. 이미지 시퀀스는 **FPS** 를 직접 지정할 수 있습니다(기본 24fps). 샷의 ORG 길이에 맞추려면 아래 [ORG 맞춤](#org-맞춤) 을 참고해 주세요.
4. **사이즈**: 프리셋(HD 720, FHD, 2K DCI, UHD, 4K DCI), 원본 가로 기준 비율(16:9, 4:3, 1:1, 1.85:1, 2.39:1), 직접 입력 중에서 고릅니다. **비율 유지** 를 켜 두면 한쪽 값만 바꿔도 다른 쪽이 짝수로 맞춰집니다.

   | 비율이 다를 때 | 내용 |
   | --- | --- |
   | 여백 | 화면 안에 맞추고 남는 곳을 검은 여백으로 채웁니다. |
   | 크롭 | 화면을 꽉 채우고 넘치는 곳을 잘라 냅니다. |
   | 늘리기 | 비율을 무시하고 늘립니다. |

5. **출력 포맷** 을 선택합니다.

   | 포맷 | 내용 |
   | --- | --- |
   | MOV | Apple ProRes 422 HQ. MOV 원본은 원본 코덱 유지 |
   | MP4 | H.264 High, CRF 17, `faststart`. MP4 원본은 원본 코덱 유지 |
   | PNG | PNG 이미지 시퀀스. 원본이 8bit 를 넘으면 16bit, 원본에 알파가 있으면 알파 유지 |
   | JPG | JPG 이미지 시퀀스 |

   - 원본 코덱 유지: ProRes(Proxy, LT, 422, HQ, 4444, XQ)·DNxHR(LB, SQ, HQ, HQX, 444)은 같은 프로파일, H.264·H.265 는 같은 픽셀 포맷(비트 깊이·크로마)으로 인코딩합니다. ProRes 4444·XQ 는 원본에 알파가 있을 때만 알파를 씁니다. 알 수 없는 코덱이면 위 표의 기본 코덱을 씁니다.
   - 컬러: YUV 영상끼리는 값과 컬러 태그를 그대로 옮깁니다. 이미지 ↔ 영상처럼 RGB·YUV 변환이 끼면 원본의 컬러 매트릭스·범위를 읽어 변환하고, YUV 영상 출력은 BT.709(limited)로 변환해 태그를 기록합니다.

6. **미리보기** 에서 원본과 결과(사이즈·맞춤 방식)를 비교합니다. 첫 프레임과 마지막 프레임 중에서 고를 수 있습니다.
7. **시작** 을 누르면 목록을 순서대로 처리하고, 완료 후 성공 / 스킵 / 실패 건수를 보여 줍니다.
   - 목록에 ORG 를 찾은 항목이 있고 처리할 항목이 있으면 시작 전에 ORG 비교 단계를 건너뛴다는 안내 창이 한 번 나옵니다. **확인하고 진행** 을 누르면 변환을 시작하고, **취소** 를 누르면 시작하지 않습니다. 앱을 실행하는 동안 한 번 확인하면 다시 묻지 않습니다. 자세한 내용은 [ORG 비교](#org-비교) 를 참고해 주세요.

창은 macOS 에서 `Cmd`+`W`, Windows 에서 `Ctrl`+`F4` 로 닫을 수 있습니다. 처리 중에는 닫히지 않습니다.

- 출력 경로 기본값은 입력과 같은 위치의 `원본이름_hold_<목표길이>s` 입니다. 사이즈를 바꾸면 `_<가로>x<세로>` 가 붙고, 길이를 늘리지 않으면 `hold` 표기는 빠집니다. ORG 맞춤은 `원본이름_org<프레임수>f` 입니다.
- PNG·JPG 시퀀스 출력은 입력 프레임 번호와 상관없이 1001번부터 저장합니다. ORG 맞춤은 ORG 첫 프레임 번호부터 저장합니다.
- 사이즈를 바꾸지 않고 같은 포맷의 시퀀스로 출력할 때 저장할 파일이 원본 프레임 파일과 하나라도 겹치면 "출력 경로가 원본 시퀀스와 같습니다. 다른 경로를 지정하세요." 오류로 처리하고 아무 파일도 쓰지 않습니다. 번호를 1001번부터 새로 매기므로 아직 읽지 않은 원본 프레임을 덮어쓰지 않도록 막습니다.
- 목표 길이가 원본보다 짧으면 처리하지 않습니다(ORG 맞춤은 예외로, 길면 뒤를 자릅니다).
- 여러 항목의 출력 경로가 같으면 상태 열에 "다른 항목과 출력 경로가 같습니다." 가 표시되고 처리하지 않습니다.
- MOV·MP4 출력에서 사이즈를 바꿀 때는 가로·세로가 짝수여야 합니다. 사이즈를 바꾸지 않은 MP4 출력은 홀수 해상도를 짝수로 보정합니다.
- 같은 이름의 출력 파일이 있으면 덮어씁니다.
- 오디오는 출력에 포함되지 않습니다.
- 창 위치와 크기는 저장되어 다음 실행 때 그대로 열립니다.
- 로그
  - macOS: `~/Library/Logs/INFX Movie Duration Extender/app.log`
  - Windows: `%LOCALAPPDATA%\INFX Movie Duration Extender\Logs\app.log`

## ORG 맞춤

ShotGrid(`https://infx.shotgrid.autodesk.com`)에 로그인하면 목록의 각 항목에서 샷을 찾아, 최신 ORG 플레이트의 프레임 수·FPS 에 맞춰 출력할 수 있습니다. 로그인하지 않으면 ShotGrid 에 접속하지 않고, 나머지 기능은 그대로 동작합니다.

### 로그인

- 앱을 실행하면 로그인 창이 열립니다. 창을 닫았다면 목록 **ORG** 열의 **로그인** 버튼이나 설정 패널 **ORG 맞춤** 절의 **ShotGrid 로그인** 버튼으로 다시 열 수 있습니다.
- **브라우저에서 로그인** 을 누르면 기본 브라우저에서 ShotGrid 승인 화면이 열립니다. 브라우저에서 ShotGrid(Autodesk 계정)에 로그인한 상태로 승인하면 앱이 자동으로 로그인됩니다. 앱에는 아이디·비밀번호를 입력하지 않습니다.
- 승인을 기다리는 동안(최대 3분) 로그인 창에 "브라우저에서 승인해 주세요…" 가 표시됩니다. 거부·만료·시간 초과·연결 실패는 별도 팝업 없이 로그인 창에 이유가 표시되며, 버튼을 다시 눌러 새로 요청할 수 있습니다.
- 로그인은 필수입니다. 로그인하지 않고 로그인 창을 닫으면 앱이 종료됩니다. 로그아웃하면 로그인 창이 다시 열립니다.
- 로그인하면 ShotGrid 아이디와 session token 을 이 PC 의 사용자 설정(Windows 레지스트리, macOS 환경설정)에 저장하고, 다음 실행부터 창 없이 자동으로 로그인합니다. 로그아웃하면 지웁니다.
- 저장한 session token 이 만료되면(ShotGrid 사이트 설정에 따름) 저장값을 지우고 로그인 창을 다시 띄웁니다. 사용 중에 만료되면 로그아웃 상태로 바뀌고 설정 패널에 "로그인이 만료되었습니다. 다시 로그인해 주세요." 가 표시됩니다. 다시 승인해 주세요.
- 로그아웃은 설정 패널 **ORG 맞춤** 절의 **로그아웃** 버튼으로 합니다. 연결과 저장한 로그인을 지우고, 목록의 ORG 정보와 ORG 맞춤을 풀어 로그인 전 상태로 되돌립니다(목표 길이는 그대로 둡니다).
- ShotGrid 에서는 조회만 하고 값을 바꾸지 않습니다.

### 샷과 ORG 를 찾는 방법

1. 입력 파일 이름(시퀀스는 프레임 번호를 뺀 이름)과 code 가 같은 Version 이 있으면 그 Version 의 샷을 씁니다.
2. 없으면 파일 이름과 상위 폴더 2단계 이름을 `_`, `.`, `-` 로 나눈 조각을 이어 붙인 후보 중 Shot code 와 일치하는 가장 긴 것을 씁니다. 가장 긴 후보가 여러 샷(여러 프로젝트 포함)과 일치하면 찾지 못한 것으로 보고 이유를 보여 줍니다.
3. 그 샷의 `plate` Task 에서 code 가 `<샷>_org_v<번호>` 인 Version 중 번호가 가장 큰 것의 첫·끝 프레임(`sg_first_frame`, `sg_last_frame`)을 ORG 범위로 씁니다.
4. FPS 는 프로젝트의 납품 FPS(`sg_delivery_fps`)입니다. 값이 없으면 입력 FPS 를 그대로 씁니다.

로그인하면 목록 전체를 차례로 조회하고, 로그인 뒤에 추가한 항목은 추가할 때 조회합니다.

| ORG 버튼 | 내용 |
| --- | --- |
| 로그인 | 로그인 전입니다. 누르면 로그인 창이 열립니다. |
| 확인 중… | ShotGrid 에서 ORG 를 찾는 중입니다. |
| 없음 | 찾지 못했습니다. 버튼에 마우스를 올리면 이유가 나오고, 누르면 샷 코드를 직접 입력해 다시 찾습니다. |
| ORG 125f | 찾은 ORG 의 프레임 수입니다. 누르면 그 항목을 ORG 길이로 맞춥니다. 툴팁에 샷·프레임 범위·FPS 와 org Version 이름이 나옵니다. |
| ORG 125f · 적용 | ORG 맞춤이 적용된 상태입니다(초록). 결과 열에 ORG 프레임 수·FPS 가 표시됩니다. |

### 맞추는 규칙

- 설정 패널의 **ORG 길이로** 는 선택 항목 중 ORG 를 찾은 항목에 모두 적용합니다.
- 입력을 앞에서부터 그대로 쓰고, ORG 보다 길면 뒤를 자르고 짧으면 마지막 프레임을 반복합니다. 전체를 늘이거나 줄이지 않습니다.
- PNG·JPG 시퀀스로 출력하면 ORG 첫 프레임 번호(예: 1001)부터 저장합니다.
- **FPS 맞춤** 은 ORG 맞춤을 적용한 항목에서만 바꿀 수 있습니다.

  | FPS 맞춤 | 내용 |
  | --- | --- |
  | 컷 편집 (프레임 1:1, 기본) | 입력 N번째 프레임이 그대로 출력 N번째 프레임이 됩니다. 프레임은 그대로 두고 FPS 표기만 바꿉니다. |
  | 시간 유지 (FPS 변환) | 초 단위 움직임이 같도록 프레임을 복제·생략해 FPS 를 바꾼 뒤(24→30 등) ORG 프레임 수로 자르거나 늘립니다. |

- ORG 맞춤을 풀려면 목표 길이를 바꾸거나 **원본 길이로**, 상단 **선택 항목에 적용** 을 누릅니다.

### ORG 비교

사내 Flova 의 Media Duration Extender 에는 ORG 이미지와 결과물을 큰 창에서 비교하는 **ORG와 비교** 기능이 있습니다. 이 기능은 사내(폐쇄망) 스토리지에 등록된 ORG JPG 를 직접 읽어야 하므로, 사내 스토리지에 접근할 수 없는 이 전용 앱에서는 제공하지 않습니다.

- 목록에 ORG 를 찾은 항목이 있으면 **시작** 을 눌러 처리할 항목이 있을 때 ORG 비교 단계를 건너뛰고 변환을 진행한다는 안내 창이 나옵니다. **확인하고 진행** 을 누르면 바로 변환을 시작합니다.
- 앱을 실행하는 동안 한 번 확인하면 다시 묻지 않습니다. 확인 여부는 저장하지 않으므로 앱을 다시 실행하면 처음 시작할 때 다시 안내합니다.
- 변환 도중에는 이 안내로 알림 창이 뜨지 않습니다.
- ORG 비교가 필요하면 사내 Flova 의 Media Duration Extender 에서 확인해 주세요.

## 개발

### macOS

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
scripts/fetch_ffmpeg.sh          # vendor/ffmpeg/ 에 ffmpeg, ffprobe 내려받기
```

```bash
.venv/bin/python run.py          # 실행
.venv/bin/pytest                 # 테스트 (ffmpeg 가 없으면 통합 테스트는 건너뜁니다)
.venv/bin/ruff check .           # lint
```

### Windows

```powershell
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements-dev.txt
pwsh scripts\fetch_ffmpeg.ps1    # vendor\ffmpeg\ 에 ffmpeg.exe, ffprobe.exe 내려받기
```

```powershell
.venv\Scripts\python run.py     # 실행
.venv\Scripts\pytest            # 테스트 (ffmpeg 가 없으면 통합 테스트는 건너뜁니다)
.venv\Scripts\ruff check .      # lint
```

### 빌드

macOS 용은 macOS 에서, Windows 용은 Windows 에서 각각 빌드합니다. Windows 설치 파일 생성에는 Inno Setup 6 이 필요합니다(`winget install JRSoftware.InnoSetup`).

```bash
scripts/build_app.sh             # macOS
```

```powershell
pwsh scripts\build_app.ps1       # Windows
```

| 산출물 | 내용 |
| --- | --- |
| `dist/INFX Movie Duration Extender.app` | ad-hoc 서명된 앱 번들 |
| `dist/INFX-Movie-Duration-Extender-<버전>-arm64.dmg` | 배포용 디스크 이미지 |
| `dist/INFX-Movie-Duration-Extender-<버전>-arm64.dmg.sha256` | 자동 업데이트용 해시 |
| `dist/INFX Movie Duration Extender/` | Windows 실행 폴더 (exe + `_internal`) |
| `dist/INFX-Movie-Duration-Extender-<버전>-win64-setup.exe` | Windows 배포용 설치 파일 |
| `dist/INFX-Movie-Duration-Extender-<버전>-win64-setup.exe.sha256` | Windows 자동 업데이트용 해시 |

버전은 `src/mde/__init__.py` 의 `__version__` 을 사용합니다.

### 릴리즈

릴리즈는 항상 macOS 와 Windows 를 **같은 버전으로 함께** 냅니다. 한 OS 만 수정한 경우에도 다음 버전으로 올려 두 OS 배포 파일을 모두 다시 올립니다. 자동 업데이트가 최신 릴리즈 1개만 조회하므로, 한 OS 의 파일이 빠지면 그 OS 앱의 업데이트 확인이 오류로 끝납니다.

1. `__version__` 을 다음 버전으로 올리고 커밋·푸시합니다.
2. macOS 에서 `scripts/build_app.sh`, Windows 에서 `scripts\build_app.ps1` 로 각각 빌드합니다. Claude Code 로 릴리즈할 때는 Windows 세션이 Remote Control 로 연결된 Mac 세션에 macOS 빌드·업로드를 맡깁니다(절차는 `CLAUDE.md` 참고).
3. `v<버전>` 태그로 GitHub Release 를 만들고 **DMG, 설치 파일(setup.exe)과 각각의 `.sha256` 파일 4개를 모두** 올립니다. 4개가 모두 올라가기 전에는 릴리즈를 공개하지 않습니다(draft 로 만들어 두었다가 마지막에 공개).

```bash
gh release create v<버전> --draft --title "INFX Movie Duration Extender <버전>" --notes "변경 내용" dist/*.dmg dist/*.dmg.sha256
gh release upload v<버전> dist/*-win64-setup.exe dist/*-win64-setup.exe.sha256   # 다른 OS 에서 빌드한 파일 추가
gh release edit v<버전> --draft=false                                   # 4개 확인 후 공개
```

### 구조

| 경로 | 내용 |
| --- | --- |
| `src/mde/core.py` | 입력 분석, 길이 계산, 시퀀스 복제, ffmpeg 실행 |
| `src/mde/ffmpeg_cmd.py` | 출력 포맷별 인코딩 인자, 원본 코덱 유지용 코덱 사양, 컬러 관리 필터 |
| `src/mde/shotgrid.py` | ShotGrid 로그인, 샷 인식, 최신 ORG 플레이트 프레임 범위·납품 FPS 조회(읽기 전용) |
| `src/mde/ffmpeg_bin.py` | 내장 ffmpeg / ffprobe 경로 해석 |
| `src/mde/updater.py` | GitHub Release 확인, 다운로드, 해시 검증, 교체·설치 스크립트 |
| `src/mde/update_ui.py` | 업데이트 진행 창, 수동 업데이트 확인, macOS 첫 실행 설치 위치 정리 |
| `src/mde/relocate.py` | macOS 응용 프로그램 폴더로 옮기기, 이전 버전 사본 찾기·휴지통 이동 |
| `src/mde/app.py` | PySide6 UI |
| `run.py` | 실행 진입점 |
| `mde.spec` | PyInstaller 빌드 설정 (macOS / Windows 공용) |
| `scripts/build_app.sh`, `scripts/build_app.ps1` | 빌드와 DMG(macOS) / 설치 파일(Windows) 생성 |
| `installer.iss` | Windows 설치 파일 설정 (Inno Setup) |
| `assets/` | 앱 아이콘 원본(`icon.svg`)과 생성 파일(`icon.png`, `icon.ico`, `icon.icns`) |
| `scripts/make_icons.py` | `assets/icon.svg` 로 앱 아이콘 파일(png, ico, icns)을 만드는 스크립트 |
| `scripts/fetch_ffmpeg.sh`, `scripts/fetch_ffmpeg.ps1` | 내장 ffmpeg 다운로드 (출처·해시 고정) |

## 라이선스

Copyright (C) 2026 INFX Studios

이 프로그램은 GNU General Public License v3 에 따라 배포됩니다. 전문은 [LICENSE](LICENSE) 를 참고해 주세요.

내장된 ffmpeg / ffprobe 는 libx264, libx265 를 포함한 GPL v3 빌드이며, 출처와 소스 코드 위치는 [vendor/ffmpeg/README.md](vendor/ffmpeg/README.md) 에 있습니다.
UI 는 [PySide6](https://pypi.org/project/PySide6/) (LGPL v3) 을 사용합니다.
ShotGrid 조회에는 [shotgun-api3](https://pypi.org/project/shotgun-api3/) (BSD 3-Clause) 를 사용합니다.
