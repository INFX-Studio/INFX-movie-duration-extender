"""macOS 설치 위치 정리.

- 정식 위치(응용 프로그램 폴더)가 아닌 곳에서 실행되면 자신을 정식 위치로 복사하고 그 사본을 다시 실행합니다.
- 정식 위치에서 실행 중이면 Spotlight 로 다른 위치의 이전 버전 사본을 찾아 휴지통으로 옮깁니다.

외부 명령 실행과 휴지통 이동은 인자로 받아 테스트에서 바꿔 끼울 수 있게 했습니다.
"""

from __future__ import annotations

import logging
import os
import plistlib
import shutil
import subprocess
from collections.abc import Callable, Iterable
from pathlib import PurePosixPath

from . import updater

log = logging.getLogger(__name__)

# mde.spec 의 bundle_identifier 와 같은 값입니다.
BUNDLE_ID = 'kr.infx.movie-duration-extender'
RELOCATED_ARG = '--relocated'


def bundle_version(bundle: str) -> str:
    with open(os.path.join(bundle, 'Contents', 'Info.plist'), 'rb') as f:
        return plistlib.load(f)['CFBundleShortVersionString']


def find_bundles(run: Callable = subprocess.run) -> list[str]:
    """Spotlight 에서 이 앱의 bundle identifier 를 가진 번들 경로를 모두 찾습니다."""
    result = run(
        ['mdfind', f"kMDItemCFBundleIdentifier == '{BUNDLE_ID}'"],
        capture_output=True,
        text=True,
        check=True,
    )
    return [line for line in result.stdout.splitlines() if line]


def old_copies(
    paths: Iterable[str],
    self_bundle: str,
    current_version: str,
    read_version: Callable[[str], str] = bundle_version,
) -> list[str]:
    """휴지통으로 옮길 사본만 고릅니다.

    자기 자신, 마운트된 디스크(`/Volumes/`), 휴지통, App Translocation 경로, 현재보다 높은 버전은 제외합니다.
    Spotlight 색인이 오래되어 Info.plist 를 읽지 못하거나 버전 형식이 다른 사본도 로그만 남기고 제외합니다.
    """
    me = os.path.realpath(self_bundle)
    copies = []
    for path in paths:
        parts = PurePosixPath(path).parts
        if path.startswith('/Volumes/') or '.Trash' in parts or 'AppTranslocation' in parts:
            continue
        if os.path.realpath(path) == me:
            continue
        try:
            newer = updater.is_newer(read_version(path), current_version)
        except Exception:  # 사본 하나를 읽지 못해도 나머지 정리는 계속합니다.
            log.warning('사본의 버전을 읽지 못해 건너뜁니다: %s', path, exc_info=True)
            continue
        if newer:
            continue
        copies.append(path)
    return copies


def newer_installed(target: str, current_version: str, read_version: Callable[[str], str] = bundle_version) -> bool:
    """target 에 현재보다 높은 버전이 설치되어 있는지 확인합니다. 버전을 읽지 못하면 False(덮어쓰기) 입니다."""
    if not os.path.exists(target):
        return False
    try:
        return updater.is_newer(read_version(target), current_version)
    except Exception:  # 읽지 못한 번들은 덮어써서 바로잡습니다.
        log.warning('설치된 번들의 버전을 읽지 못해 덮어씁니다: %s', target, exc_info=True)
        return False


def launch(target: str, run: Callable = subprocess.run) -> None:
    """설치된 번들을 새 프로세스로 실행합니다. 호출 측은 곧바로 종료해야 합니다."""
    run(['open', '-n', target], check=True)


def relocate(bundle: str, target: str, run: Callable = subprocess.run) -> None:
    """번들을 target 으로 복사하고 격리 속성을 지운 뒤 복사본을 다시 실행합니다. 호출 측은 곧바로 종료해야 합니다.

    `<target>.new` 로 먼저 복사하므로 복사에 실패해도 기존 번들은 그대로 남습니다.
    """
    staging = f'{target}.new'
    os.makedirs(os.path.dirname(target), exist_ok=True)
    if os.path.exists(staging):
        shutil.rmtree(staging)
    try:
        run(['ditto', bundle, staging], check=True)
        # 격리 속성이 남아 있으면 복사본도 다시 App Translocation 으로 실행되어 옮기기가 반복됩니다.
        run(['xattr', '-dr', 'com.apple.quarantine', staging], check=True)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    if os.path.exists(target):
        shutil.rmtree(target)
    os.rename(staging, target)
    run(['open', '-n', target, '--args', RELOCATED_ARG], check=True)


def move_to_trash(paths: Iterable[str], trash: Callable[[str], bool]) -> tuple[list[str], list[str]]:
    """각 경로를 휴지통으로 옮기고 (옮긴 경로, 옮기지 못한 경로)를 돌려줍니다."""
    moved, failed = [], []
    for path in paths:
        (moved if trash(path) else failed).append(path)
    return moved, failed
