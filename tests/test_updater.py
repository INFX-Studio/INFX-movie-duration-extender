"""GitHub Release 기반 자동 업데이트 로직 테스트 (네트워크 호출 없음)."""

from __future__ import annotations

import codecs
import hashlib
import json
from pathlib import Path

import pytest

from mde import updater

DMG = 'INFX-Movie-Duration-Extender-1.2.0-arm64.dmg'
SETUP = 'INFX-Movie-Duration-Extender-1.2.0-win64-setup.exe'
RELEASE = {
    'tag_name': 'v1.2.0',
    'assets': [
        {'name': DMG, 'browser_download_url': 'https://x/app.dmg'},
        {'name': f'{DMG}.sha256', 'browser_download_url': 'https://x/app.dmg.sha256'},
        {'name': SETUP, 'browser_download_url': 'https://x/setup.exe'},
        {'name': f'{SETUP}.sha256', 'browser_download_url': 'https://x/setup.exe.sha256'},
    ],
}


@pytest.fixture
def mac(monkeypatch):
    monkeypatch.setattr(updater, 'IS_WINDOWS', False)


@pytest.fixture
def win(monkeypatch):
    monkeypatch.setattr(updater, 'IS_WINDOWS', True)


def test_parse_version():
    assert updater.parse_version('v1.2.3') == (1, 2, 3)
    assert updater.parse_version('1.10.0') == (1, 10, 0)
    with pytest.raises(ValueError):
        updater.parse_version('latest')


def test_is_newer():
    assert updater.is_newer('v1.2.0', '1.1.9')
    assert not updater.is_newer('v1.2.0', '1.2.0')
    assert not updater.is_newer('v1.2.0', '1.10.0')


def test_release_info_from_json_macos(mac):
    info = updater.ReleaseInfo.from_json(RELEASE)
    assert info.tag == 'v1.2.0'
    assert info.asset_name == DMG
    assert info.asset_url == 'https://x/app.dmg'
    assert info.sha256_url == 'https://x/app.dmg.sha256'


def test_release_info_from_json_windows(win):
    info = updater.ReleaseInfo.from_json(RELEASE)
    assert info.asset_name == SETUP
    assert info.asset_url == 'https://x/setup.exe'
    assert info.sha256_url == 'https://x/setup.exe.sha256'


def test_release_info_windows_ignores_legacy_zip(win):
    legacy = 'INFX-Movie-Duration-Extender-1.0.2-win64.zip'
    assets = [
        {'name': legacy, 'browser_download_url': 'https://x/app.zip'},
        {'name': f'{legacy}.sha256', 'browser_download_url': 'https://x/app.zip.sha256'},
    ]
    with pytest.raises(updater.UpdateError):
        updater.ReleaseInfo.from_json({'tag_name': 'v1.0.2', 'assets': assets})


def test_release_info_requires_both_assets(mac):
    with pytest.raises(updater.UpdateError):
        updater.ReleaseInfo.from_json({'tag_name': 'v1.0.0', 'assets': RELEASE['assets'][:1]})


def test_release_info_ignores_other_platform_assets(win):
    with pytest.raises(updater.UpdateError):
        updater.ReleaseInfo.from_json({'tag_name': 'v1.0.0', 'assets': RELEASE['assets'][:2]})


def test_parse_sha256_file_accepts_shasum_format(tmp_path):
    digest = 'a' * 64
    assert updater.parse_sha256_text(f'{digest}  INFX.dmg\n') == digest
    assert updater.parse_sha256_text(f'{digest.upper()}\n') == digest
    with pytest.raises(updater.UpdateError):
        updater.parse_sha256_text('not a hash')


def test_verify_sha256(tmp_path):
    f = tmp_path / 'a.dmg'
    f.write_bytes(b'hello')
    good = hashlib.sha256(b'hello').hexdigest()
    updater.verify_sha256(str(f), good)
    with pytest.raises(updater.UpdateError):
        updater.verify_sha256(str(f), '0' * 64)


APP = 'INFX Movie Duration Extender.app'
EXE_IN_BUNDLE = 'Contents/MacOS/INFX Movie Duration Extender'


@pytest.fixture
def home(monkeypatch, tmp_path):
    home = tmp_path / 'home'
    home.mkdir()
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.setenv('USERPROFILE', str(home))  # Windows 의 expanduser 는 USERPROFILE 을 봅니다.
    return home


def _run_from(monkeypatch, bundle):
    monkeypatch.setattr(updater.sys, 'frozen', True, raising=False)
    monkeypatch.setattr(updater.sys, 'executable', f'{bundle}/{EXE_IN_BUNDLE}')


def test_running_bundle_path_only_when_frozen(mac, monkeypatch):
    monkeypatch.setattr(updater.sys, 'frozen', False, raising=False)
    assert updater.running_bundle_path() is None
    _run_from(monkeypatch, f'/Volumes/INFX/{APP}')
    assert updater.running_bundle_path() == f'/Volumes/INFX/{APP}'


def test_is_canonical_location(mac, home):
    assert updater.is_canonical(f'/Applications/{APP}')
    assert updater.is_canonical(f'{home}/Applications/{APP}')
    assert not updater.is_canonical(f'/Applications/Tools/{APP}')
    assert not updater.is_canonical(f'{home}/Downloads/{APP}')
    assert not updater.is_canonical(f'/Volumes/INFX/{APP}')


def test_mac_target_path_keeps_canonical_bundle(mac, home, monkeypatch):
    monkeypatch.setattr(updater, '_can_write', lambda path: False)
    assert updater.mac_target_path(f'{home}/Applications/{APP}') == f'{home}/Applications/{APP}'
    assert updater.mac_target_path(f'/Applications/{APP}') == f'/Applications/{APP}'


def test_mac_target_path_moves_others_to_applications(mac, home, monkeypatch):
    monkeypatch.setattr(updater, '_can_write', lambda path: path == '/Applications')
    assert updater.mac_target_path(f'{home}/Downloads/{APP}') == f'/Applications/{APP}'


def test_mac_target_path_uses_home_applications_without_permission(mac, home, monkeypatch):
    monkeypatch.setattr(updater, '_can_write', lambda path: False)
    assert updater.mac_target_path(f'/Volumes/INFX/{APP}') == f'{home}/Applications/{APP}'


def test_installed_app_path_macos_any_location_when_frozen(mac, home, monkeypatch):
    monkeypatch.setattr(updater.sys, 'frozen', False, raising=False)
    assert updater.installed_app_path() is None

    monkeypatch.setattr(updater, '_can_write', lambda path: True)
    _run_from(monkeypatch, f'/Applications/{APP}')
    assert updater.installed_app_path() == f'/Applications/{APP}'

    _run_from(monkeypatch, f'{home}/Downloads/{APP}')
    assert updater.installed_app_path() == f'/Applications/{APP}'


def test_installed_app_path_windows_is_exe_folder_when_frozen(win, monkeypatch):
    monkeypatch.setattr(updater.sys, 'frozen', False, raising=False)
    assert updater.installed_app_path() is None

    monkeypatch.setattr(updater.sys, 'frozen', True, raising=False)
    exe = r'D:\Tools\INFX Movie Duration Extender\INFX Movie Duration Extender.exe'
    monkeypatch.setattr(updater.sys, 'executable', exe)
    assert updater.installed_app_path() == r'D:\Tools\INFX Movie Duration Extender'


def test_helper_script_swaps_bundle_then_relaunches(mac, tmp_path):
    script = updater.write_helper_script(
        pid=1234,
        asset_path=str(tmp_path / 'new.dmg'),
        app_path='/Applications/INFX Movie Duration Extender.app',
        work_dir=str(tmp_path),
    )
    text = Path(script).read_text(encoding='utf-8')
    assert text.startswith('#!/bin/bash')
    assert 'PID=1234' in text and 'kill -0 "$PID"' in text
    assert 'hdiutil attach' in text and 'hdiutil detach' in text
    # 새 번들을 임시 이름으로 복사한 뒤 교체해야 실패 시 기존 앱이 남습니다.
    assert text.index('ditto') < text.index('rm -rf "$APP"') < text.index('mv "$APP.new" "$APP"')
    assert text.rstrip().endswith('open "$APP"')
    # ~/Applications 처럼 대상 폴더가 없을 수 있으므로 복사 전에 만듭니다.
    assert text.index('mkdir -p "$(dirname "$APP")"') < text.index('ditto')


def test_windows_helper_script_runs_silent_installer_then_relaunches(win, monkeypatch, tmp_path):
    monkeypatch.setattr(updater.sys, 'executable', r"D:\It's\App\INFX Movie Duration Extender.exe")
    script = updater.write_helper_script(
        pid=1234,
        asset_path=r'C:\Temp\setup.exe',
        app_path=r"D:\It's\App",
        work_dir=str(tmp_path),
    )
    assert script.endswith('.ps1')
    raw = Path(script).read_bytes()
    # Windows PowerShell 5.1 은 BOM 이 있어야 한글 경로를 UTF-8 로 읽습니다.
    assert raw.startswith(codecs.BOM_UTF8)
    text = raw.decode('utf-8-sig')
    assert r"$Setup = 'C:\Temp\setup.exe'" in text
    assert r"$App = 'D:\It''s\App'" in text
    # 앱이 종료된 뒤 설치 파일을 조용히 실행하고, 설치가 끝나면 앱을 다시 실행합니다.
    assert text.index('Wait-Process -Id 1234') < text.index('Start-Process -FilePath $Setup')
    assert '/VERYSILENT' in text and '/SUPPRESSMSGBOXES' in text and '/NORESTART' in text
    assert '/DIR=' in text and '-Wait' in text
    # Expand-Archive 로 폴더를 교체하던 zip 방식은 더 이상 쓰지 않습니다.
    assert 'Expand-Archive' not in text and 'Remove-Item -LiteralPath $App' not in text
    assert text.rstrip().endswith("Start-Process -FilePath (Join-Path $App 'INFX Movie Duration Extender.exe')")


def test_check_for_update_uses_fetch_json(mac, monkeypatch):
    monkeypatch.setattr(updater, 'fetch_json', lambda url, timeout: json.loads(json.dumps(RELEASE)))
    assert updater.check_for_update('1.0.0').tag == 'v1.2.0'
    assert updater.check_for_update('1.2.0') is None


class _FakeResponse:
    def __init__(self, body: bytes):
        self.headers = {'Content-Length': str(len(body))}
        self._body = body

    def read(self, *_):
        body, self._body = self._body, b''
        return body

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


def test_https_requests_use_certifi_ca_bundle(monkeypatch, tmp_path):
    import certifi

    cafiles = []
    contexts = []

    def fake_context(*, cafile=None):
        cafiles.append(cafile)
        return object()

    def fake_urlopen(request, timeout, context=None):
        contexts.append(context)
        return _FakeResponse(b'{}')

    monkeypatch.setattr(updater.ssl, 'create_default_context', fake_context)
    monkeypatch.setattr(updater.urllib.request, 'urlopen', fake_urlopen)
    updater.fetch_json('https://x/a', 1)
    updater.fetch_text('https://x/b', 1)
    updater.download('https://x/c', str(tmp_path / 'c'), 1)
    assert cafiles == [certifi.where()] * 3
    assert len(contexts) == 3 and all(ctx is not None for ctx in contexts)
