"""macOS 설치 위치 정리 로직 테스트 (실제 파일 이동·외부 명령 실행 없음)."""

from __future__ import annotations

import os
import plistlib
import shutil
import subprocess
from pathlib import Path

import pytest

from mde import relocate

APP = 'INFX Movie Duration Extender.app'


def _make_bundle(path, version):
    contents = path / 'Contents'
    contents.mkdir(parents=True)
    with open(contents / 'Info.plist', 'wb') as f:
        plistlib.dump({'CFBundleShortVersionString': version}, f)
    return str(path)


def test_bundle_id_matches_spec():
    assert relocate.BUNDLE_ID == 'kr.infx.movie-duration-extender'


def test_bundle_version_reads_info_plist(tmp_path):
    bundle = _make_bundle(tmp_path / APP, '1.0.2')
    assert relocate.bundle_version(bundle) == '1.0.2'


def test_find_bundles_queries_spotlight_by_bundle_id():
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return subprocess.CompletedProcess(cmd, 0, stdout=f'/Applications/{APP}\n/Users/me/Downloads/{APP}\n\n')

    assert relocate.find_bundles(run=fake_run) == [f'/Applications/{APP}', f'/Users/me/Downloads/{APP}']
    cmd, kwargs = calls[0]
    assert cmd == ['mdfind', "kMDItemCFBundleIdentifier == 'kr.infx.movie-duration-extender'"]
    assert kwargs['capture_output'] and kwargs['text']


def test_old_copies_excludes_self_mounts_trash_translocation_and_newer(tmp_path):
    me = _make_bundle(tmp_path / 'Applications' / APP, '1.1.0')
    old = _make_bundle(tmp_path / 'Downloads' / APP, '1.0.2')
    same = _make_bundle(tmp_path / 'Desktop' / APP, '1.1.0')
    newer = _make_bundle(tmp_path / 'Other' / APP, '1.2.0')
    self_alias = str(tmp_path / 'Applications' / '.' / APP)
    paths = [
        me,
        self_alias,
        old,
        same,
        newer,
        f'/Volumes/INFX/{APP}',
        f'{tmp_path}/.Trash/{APP}',
        f'/private/var/folders/ab/cd/T/AppTranslocation/1234/d/{APP}',
    ]
    assert relocate.old_copies(paths, me, '1.1.0') == [old, same]


class _FakeRun:
    """ditto 는 대상 폴더를 만들고, fail_on 에 지정한 명령은 실패시킵니다."""

    def __init__(self, fail_on=None):
        self.calls = []
        self.fail_on = fail_on

    def __call__(self, cmd, **kwargs):
        self.calls.append((cmd, kwargs))
        if cmd[0] == 'ditto':
            dest = Path(cmd[2])
            dest.mkdir(parents=True)
            (dest / 'copied.txt').write_text('new')
        if cmd[0] == self.fail_on:
            raise subprocess.CalledProcessError(1, cmd)


def test_relocate_copies_to_new_then_swaps_and_relaunches(tmp_path):
    source = _make_bundle(tmp_path / 'Downloads' / APP, '1.1.0')
    target_dir = tmp_path / 'home' / 'Applications'
    target = target_dir / APP
    new = f'{target}.new'
    run = _FakeRun()
    relocate.relocate(source, str(target), run=run)
    assert [cmd for cmd, _ in run.calls] == [
        ['ditto', source, new],
        ['xattr', '-dr', 'com.apple.quarantine', new],
        ['open', '-n', str(target), '--args', '--relocated'],
    ]
    assert all(kw.get('check') for _, kw in run.calls)
    assert (target / 'copied.txt').read_text() == 'new'
    assert not Path(new).exists()


def test_relocate_replaces_existing_bundle_and_stale_new(tmp_path):
    source = _make_bundle(tmp_path / 'Downloads' / APP, '1.1.0')
    target = tmp_path / 'Applications' / APP
    _make_bundle(target, '1.0.0')
    (target / 'stale.txt').write_text('old')
    leftover = Path(f'{target}.new')
    leftover.mkdir()
    (leftover / 'leftover.txt').write_text('x')
    relocate.relocate(source, str(target), run=_FakeRun())
    assert sorted(p.name for p in target.iterdir()) == ['copied.txt']
    assert not leftover.exists()


@pytest.mark.parametrize('fail_on', ['ditto', 'xattr'])
def test_relocate_keeps_existing_bundle_when_copy_fails(tmp_path, fail_on):
    source = _make_bundle(tmp_path / 'Downloads' / APP, '1.1.0')
    target = tmp_path / 'Applications' / APP
    _make_bundle(target, '1.0.0')
    run = _FakeRun(fail_on=fail_on)
    with pytest.raises(subprocess.CalledProcessError):
        relocate.relocate(source, str(target), run=run)
    assert relocate.bundle_version(str(target)) == '1.0.0'
    assert not Path(f'{target}.new').exists()
    assert 'open' not in [cmd[0] for cmd, _ in run.calls]


def test_newer_installed_compares_target_version(tmp_path):
    target = tmp_path / 'Applications' / APP
    assert not relocate.newer_installed(str(target), '1.1.0')
    _make_bundle(target, '1.2.0')
    assert relocate.newer_installed(str(target), '1.1.0')
    assert not relocate.newer_installed(str(target), '1.2.0')


def test_newer_installed_unreadable_target_is_overwritten(tmp_path, caplog):
    target = tmp_path / 'Applications' / APP
    target.mkdir(parents=True)  # Info.plist 없음
    with caplog.at_level('WARNING'):
        assert not relocate.newer_installed(str(target), '1.1.0')
    assert str(target) in caplog.text


def test_launch_opens_without_relocated_arg():
    calls = []
    relocate.launch('/Applications/X.app', run=lambda cmd, **kw: calls.append((cmd, kw)))
    assert calls == [(['open', '-n', '/Applications/X.app'], {'check': True})]


def test_old_copies_skips_unreadable_or_invalid_versions(tmp_path, caplog):
    me = _make_bundle(tmp_path / 'Applications' / APP, '1.1.0')
    missing = str(tmp_path / 'Gone' / APP)
    odd = _make_bundle(tmp_path / 'Odd' / APP, 'beta')
    old = _make_bundle(tmp_path / 'Downloads' / APP, '1.0.0')
    with caplog.at_level('WARNING'):
        assert relocate.old_copies([missing, odd, old], me, '1.1.0') == [old]
    assert missing in caplog.text and odd in caplog.text


def test_move_to_trash_reports_moved_and_failed():
    trashed = []

    def fake_trash(path):
        trashed.append(path)
        return path != '/b.app'

    moved, failed = relocate.move_to_trash(['/a.app', '/b.app', '/c.app'], fake_trash)
    assert trashed == ['/a.app', '/b.app', '/c.app']
    assert moved == ['/a.app', '/c.app']
    assert failed == ['/b.app']


def _ps_output(*lines):
    return lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, stdout='\n'.join(lines) + '\n')


def test_is_running_detects_other_process_of_target():
    target = f'/Applications/{APP}'
    calls = []
    out = _ps_output('    1 /sbin/launchd', f'  4321 {target}/Contents/MacOS/INFX Movie Duration Extender')

    def run(cmd, **kw):
        calls.append((cmd, kw))
        return out(cmd, **kw)

    assert relocate.is_running(target, run=run)
    cmd, kw = calls[0]
    assert cmd == ['ps', '-axo', 'pid=,comm=']
    assert kw['capture_output'] and kw['text'] and kw['check']


def test_is_running_ignores_self_and_other_bundles():
    target = f'/Applications/{APP}'
    run = _ps_output(
        f'{os.getpid()} {target}/Contents/MacOS/INFX Movie Duration Extender',
        f'  77 /Applications/Other {APP}/Contents/MacOS/X',
        f'  78 /Volumes/INFX/{APP}/Contents/MacOS/X',
    )
    assert not relocate.is_running(target, run=run)


def test_activate_opens_without_new_instance():
    calls = []
    relocate.activate('/Applications/X.app', run=lambda cmd, **kw: calls.append((cmd, kw)))
    assert calls == [(['open', '/Applications/X.app'], {'check': True})]


def _old_target(tmp_path):
    source = _make_bundle(tmp_path / 'Downloads' / APP, '1.1.0')
    target = tmp_path / 'Applications' / APP
    _make_bundle(target, '1.0.0')
    return source, target, Path(f'{target}.old')


def test_relocate_restores_backup_left_by_failed_run(tmp_path):
    source, target, backup = _old_target(tmp_path)
    target.rename(backup)
    with pytest.raises(subprocess.CalledProcessError):
        relocate.relocate(source, str(target), run=_FakeRun(fail_on='ditto'))
    assert relocate.bundle_version(str(target)) == '1.0.0'
    assert not backup.exists()


def test_relocate_removes_stale_backup_when_target_exists(tmp_path):
    source, target, backup = _old_target(tmp_path)
    _make_bundle(backup, '0.9.0')
    with pytest.raises(subprocess.CalledProcessError):
        relocate.relocate(source, str(target), run=_FakeRun(fail_on='ditto'))
    assert relocate.bundle_version(str(target)) == '1.0.0'
    assert not backup.exists()


def test_relocate_success_removes_backup(tmp_path):
    source, target, backup = _old_target(tmp_path)
    run = _FakeRun()
    relocate.relocate(source, str(target), run=run)
    assert (target / 'copied.txt').exists()
    assert not backup.exists() and not Path(f'{target}.new').exists()
    assert run.calls[-1][0] == ['open', '-n', str(target), '--args', '--relocated']


def test_relocate_restores_backup_when_final_rename_fails(tmp_path, monkeypatch):
    source, target, backup = _old_target(tmp_path)
    staging = f'{target}.new'
    real_rename = os.rename

    def rename(src, dst):
        if str(src) == staging:
            raise OSError('rename failed')
        real_rename(src, dst)

    monkeypatch.setattr(relocate.os, 'rename', rename)
    run = _FakeRun()
    with pytest.raises(OSError, match='rename failed'):
        relocate.relocate(source, str(target), run=run)
    assert relocate.bundle_version(str(target)) == '1.0.0'
    assert not backup.exists()
    assert 'open' not in [cmd[0] for cmd, _ in run.calls]


def test_relocate_backup_removal_failure_only_warns(tmp_path, monkeypatch, caplog):
    source, target, backup = _old_target(tmp_path)
    real_rmtree = shutil.rmtree

    def rmtree(path, *args, **kwargs):
        if str(path) == str(backup):
            raise OSError('busy')
        real_rmtree(path, *args, **kwargs)

    monkeypatch.setattr(relocate.shutil, 'rmtree', rmtree)
    run = _FakeRun()
    with caplog.at_level('WARNING'):
        relocate.relocate(source, str(target), run=run)
    assert (target / 'copied.txt').exists()
    assert str(backup) in caplog.text
    assert run.calls[-1][0][0] == 'open'
