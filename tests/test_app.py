"""UI 스모크 테스트 (offscreen)."""

from __future__ import annotations

import os

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from mde import app as mde_app
from mde.core import FIT_CROP, ResizeSpec


@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def settings_path(tmp_path, monkeypatch):
    path = str(tmp_path / 'settings.ini')
    monkeypatch.setattr(mde_app, '_settings', lambda: QSettings(path, QSettings.Format.IniFormat))
    return path


@pytest.fixture
def window(qapp, monkeypatch, settings_path):
    messages = []
    monkeypatch.setattr(QMessageBox, 'information', lambda _parent, _title, text: messages.append(text))
    win = mde_app.MovieDurationExtender()
    win.messages = messages
    yield win
    win.close()


def _make_sequence(folder, count=5):
    folder.mkdir(parents=True, exist_ok=True)
    for frame in range(1001, 1001 + count):
        (folder / f'shot.{frame}.png').write_bytes(f'frame{frame}'.encode())


def _wait_until_idle(qapp, window, timeout_ms=10000):
    from PySide6.QtCore import QDeadlineTimer

    deadline = QDeadlineTimer(timeout_ms)
    while window._is_running() and not deadline.hasExpired():
        qapp.processEvents()
    assert not window._is_running()


def _status(window, row=0):
    return window.table.item(row, window.COL_STATUS).text()


def test_add_sequence_row_and_default_output(window, tmp_path):
    _make_sequence(tmp_path)
    window._add_paths([str(tmp_path)])
    assert window.table.rowCount() == 1
    assert window.table.item(0, window.COL_SOURCE).text().startswith('PNG SEQ · 0.208초')
    assert window.table.item(0, window.COL_RESULT).text() == 'PNG · 10.000초 · 원본 크기'
    assert window._rows[0].output_path == str(tmp_path / 'shot_hold_10s' / 'shot.%04d.png')
    assert _status(window) == '대기'
    assert window.panel.isHidden()
    assert window.summary_label.text().startswith('1개 중 1개 처리 예정')


def test_duplicate_add_asks_and_collision_blocks(window, tmp_path, monkeypatch):
    _make_sequence(tmp_path)
    window._add_paths([str(tmp_path)])

    monkeypatch.setattr(window, '_confirm_add_duplicates', lambda duplicates: False)
    window._add_paths([str(tmp_path)])
    assert window.table.rowCount() == 1

    monkeypatch.setattr(window, '_confirm_add_duplicates', lambda duplicates: True)
    window._add_paths([str(tmp_path)])
    assert window.table.rowCount() == 2
    assert _status(window, 0) == _status(window, 1) == mde_app.OUTPUT_COLLISION_TEXT

    window.table.selectRow(1)
    window.target_spin.setValue(12.0)
    assert _status(window, 0) == _status(window, 1) == '대기'


def test_panel_format_and_target_changes(window, tmp_path):
    _make_sequence(tmp_path)
    window._add_paths([str(tmp_path)])
    window.table.selectRow(0)
    assert not window.panel.isHidden()

    window.format_combo.setCurrentIndex(window.format_combo.findData('.mov'))
    assert window._rows[0].output_path == str(tmp_path / 'shot_hold_10s.mov')

    window.target_spin.setValue(0.1)
    assert _status(window).startswith('목표 길이가 원본보다 짧습니다')

    window.table.clearSelection()
    assert window.panel.isHidden()


def test_size_preset_and_lock(window, tmp_path):
    _make_sequence(tmp_path)
    window._add_paths([str(tmp_path)])
    window.table.selectRow(0)

    window.preset_combo.setCurrentIndex(2)  # FHD
    assert window._rows[0].resize == ResizeSpec(1920, 1080)
    assert window._rows[0].output_path == str(tmp_path / 'shot_hold_10s_1920x1080' / 'shot.%04d.png')

    window.width_spin.setValue(1280)
    assert window._rows[0].resize == ResizeSpec(1280, 720)

    window.fit_combo.setCurrentIndex(window.fit_combo.findData(FIT_CROP))
    assert window._rows[0].resize.fit == FIT_CROP
    assert window.table.item(0, window.COL_RESULT).text().endswith('1280×720 크롭')

    window.preset_combo.setCurrentIndex(mde_app.PRESET_KEEP)
    assert window._rows[0].resize is None


def test_odd_size_for_mp4_shows_error(window, tmp_path):
    _make_sequence(tmp_path)
    window._add_paths([str(tmp_path)])
    window.table.selectRow(0)
    window.format_combo.setCurrentIndex(window.format_combo.findData('.mp4'))
    window.preset_combo.setCurrentIndex(mde_app.PRESET_CUSTOM)
    window.lock_check.setChecked(False)
    window.width_spin.setValue(1281)
    assert _status(window) == 'MOV·MP4 출력은 가로·세로가 짝수여야 합니다.'
    assert not window.size_warning.isHidden()


def test_multi_selection_shows_mixed_and_applies_changed_field(window, tmp_path):
    _make_sequence(tmp_path / 'a')
    _make_sequence(tmp_path / 'b')
    window._add_paths([str(tmp_path)])
    window.table.selectRow(0)
    window.target_spin.setValue(12.0)

    window._select_all()
    assert window.target_spin.text() == mde_app.MIXED_TEXT
    window.format_combo.setCurrentIndex(window.format_combo.findData('.mov'))
    assert [state.output_ext for state in window._rows] == ['.mov', '.mov']
    assert [state.target_seconds for state in window._rows] == [12.0, 10.0]


def test_keep_length_sets_source_duration(window, tmp_path):
    _make_sequence(tmp_path)
    window._add_paths([str(tmp_path)])
    window.table.selectRow(0)
    window.keep_length_btn.click()
    assert _status(window) == '변경 없음'


def test_start_extends_sequence_in_worker_thread(qapp, window, tmp_path):
    _make_sequence(tmp_path, count=5)
    window._add_paths([str(tmp_path)])
    window.table.selectRow(0)
    window.fps_spin.setValue(5.0)
    window.target_spin.setValue(2.0)
    window._start()
    _wait_until_idle(qapp, window)

    assert _status(window) == '완료'
    assert len(list((tmp_path / 'shot_hold_2s').iterdir())) == 10
    assert window.messages[-1] == '처리 완료\n성공: 1\n스킵: 0\n실패: 0'
    assert window.start_btn.isEnabled()


def test_remove_and_clear(window, tmp_path):
    _make_sequence(tmp_path / 'a')
    _make_sequence(tmp_path / 'b')
    window._add_paths([str(tmp_path)])
    assert window.table.rowCount() == 2
    window.table.selectRow(0)
    window._remove_selected()
    assert window.table.rowCount() == 1
    assert len(window._rows) == 1
    window._clear_all()
    assert window.table.rowCount() == 0
    assert window.panel.isHidden()


def test_window_geometry_is_saved_and_restored(qapp, monkeypatch, settings_path):
    first = mde_app.MovieDurationExtender()
    first.resize(760, 620)  # offscreen 화면(800x800) 안의 크기
    first.close()

    second = mde_app.MovieDurationExtender()
    assert (second.width(), second.height()) == (760, 620)
    second.close()


def test_auto_updater_skips_when_not_installed(qapp, monkeypatch, caplog):
    from mde import update_ui, updater

    monkeypatch.setattr(updater, 'installed_app_path', lambda: None)
    called = []
    monkeypatch.setattr(updater, 'check_for_update', lambda v: called.append(v))
    parent = QWidget()
    au = update_ui.AutoUpdater(parent, 'X')
    au.start()
    qapp.processEvents()
    assert called == []


@pytest.fixture
def dialogs(monkeypatch):
    shown = []
    monkeypatch.setattr(QMessageBox, 'information', lambda _parent, _title, text: shown.append(('info', text)))
    monkeypatch.setattr(QMessageBox, 'warning', lambda _parent, _title, text: shown.append(('warning', text)))
    return shown


def _wait_for(qapp, predicate, timeout_ms=5000):
    from PySide6.QtCore import QDeadlineTimer

    deadline = QDeadlineTimer(timeout_ms)
    while not predicate() and not deadline.hasExpired():
        qapp.processEvents()
    assert predicate()


_UPDATERS = []


@pytest.fixture(autouse=True)
def _join_updater_threads(qapp):
    """테스트가 끝나기 전에 AutoUpdater 의 백그라운드 스레드를 끝내, GC 중 실행 중인 QThread 가 파괴되지 않게 합니다."""
    from PySide6.QtCore import QThread

    yield
    for au in _UPDATERS:
        for thread in au.findChildren(QThread):
            thread.quit()
            thread.wait(5000)
    qapp.processEvents()
    _UPDATERS.clear()


def _frozen_updater(monkeypatch, busy=False):
    from mde import update_ui, updater

    monkeypatch.setattr(updater, 'installed_app_path', lambda: '/Applications/X.app')
    au = update_ui.AutoUpdater(QWidget(), 'X', is_busy=lambda: busy)
    _UPDATERS.append(au)
    return au


def test_manual_check_reports_latest_version(qapp, monkeypatch, dialogs):
    from mde import __version__, updater

    monkeypatch.setattr(updater, 'check_for_update', lambda v: None)
    au = _frozen_updater(monkeypatch)
    au.check_now()
    _wait_for(qapp, lambda: dialogs)
    assert dialogs == [('info', f'최신 버전입니다. (현재 {__version__})')]
    _wait_for(qapp, lambda: not au.is_active())


def test_manual_check_shows_failure_reason(qapp, monkeypatch, dialogs):
    from mde import updater

    def fail(_v):
        raise OSError('CERTIFICATE_VERIFY_FAILED')

    monkeypatch.setattr(updater, 'check_for_update', fail)
    au = _frozen_updater(monkeypatch)
    au.check_now()
    _wait_for(qapp, lambda: dialogs)
    kind, text = dialogs[0]
    assert kind == 'warning' and 'CERTIFICATE_VERIFY_FAILED' in text
    _wait_for(qapp, lambda: not au.is_active())


def test_auto_check_failure_is_only_logged(qapp, monkeypatch, dialogs):
    from mde import updater

    done = []

    def fail(_v):
        done.append(True)
        raise OSError('offline')

    monkeypatch.setattr(updater, 'check_for_update', fail)
    au = _frozen_updater(monkeypatch)
    au.start()
    _wait_for(qapp, lambda: done and not au.is_active())
    assert dialogs == []


def test_manual_check_starts_update_when_found(qapp, monkeypatch, dialogs):
    from mde import update_ui, updater

    info = updater.ReleaseInfo('v9.0.0', 'a.dmg', 'https://x/a', 'https://x/a.sha256')
    monkeypatch.setattr(updater, 'check_for_update', lambda v: info)
    found = []
    monkeypatch.setattr(update_ui.AutoUpdater, '_on_found', lambda self, i: found.append(i))
    au = _frozen_updater(monkeypatch)
    au.check_now()
    _wait_for(qapp, lambda: found)
    assert found == [info]
    assert dialogs == []


def test_manual_check_blocked_while_converting(qapp, monkeypatch, dialogs):
    from mde import updater

    called = []
    monkeypatch.setattr(updater, 'check_for_update', lambda v: called.append(v))
    au = _frozen_updater(monkeypatch, busy=True)
    au.check_now()
    qapp.processEvents()
    assert called == []
    assert dialogs == [('info', '변환 작업 중입니다. 작업이 끝난 뒤 다시 시도해 주세요.')]


def test_manual_check_ignored_while_checking(qapp, monkeypatch, dialogs):
    import threading

    from mde import updater

    release = threading.Event()
    called = []

    def slow(_v):
        called.append(True)
        release.wait(5)

    monkeypatch.setattr(updater, 'check_for_update', slow)
    au = _frozen_updater(monkeypatch)
    au.start()
    au.check_now()
    release.set()
    _wait_for(qapp, lambda: not au.is_active())
    assert called == [True]
    assert dialogs == []


def test_manual_check_from_source_explains(qapp, monkeypatch, dialogs):
    from mde import update_ui, updater

    monkeypatch.setattr(updater, 'installed_app_path', lambda: None)
    called = []
    monkeypatch.setattr(updater, 'check_for_update', lambda v: called.append(v))
    au = update_ui.AutoUpdater(QWidget(), 'X')
    _UPDATERS.append(au)
    au.check_now()
    assert called == []
    assert dialogs == [('info', '패키징된 앱이 아니므로 업데이트를 확인할 수 없습니다.')]


def test_manual_download_failure_is_shown(qapp, monkeypatch, dialogs):
    au = _frozen_updater(monkeypatch)
    au._manual = True
    au._on_failed('connection reset', False)
    kind, text = dialogs[0]
    assert kind == 'warning' and 'connection reset' in text
    assert not au.is_active()


def test_menu_bar_has_update_action_on_macos(qapp, monkeypatch):
    from PySide6.QtGui import QAction

    monkeypatch.setattr(mde_app.sys, 'platform', 'darwin')
    clicked = []
    menubar = mde_app._create_menu_bar(lambda: clicked.append(True))
    actions = [a for a in menubar.findChildren(QAction) if a.text() == '업데이트 확인…']
    assert len(actions) == 1
    assert actions[0].menuRole() == QAction.MenuRole.ApplicationSpecificRole
    actions[0].trigger()
    assert clicked == [True]


def test_no_menu_bar_on_windows(qapp, monkeypatch):
    monkeypatch.setattr(mde_app.sys, 'platform', 'win32')
    assert mde_app._create_menu_bar(lambda: None) is None


# ----------------------------------------------------------------------
# macOS 설치 위치 정리 (첫 실행)
# ----------------------------------------------------------------------


@pytest.fixture
def install_env(monkeypatch):
    from mde import relocate, updater

    env = {'relocated': [], 'trashed': []}
    monkeypatch.setattr(updater, 'mac_target_path', lambda bundle: '/Applications/X.app')
    monkeypatch.setattr(relocate, 'relocate', lambda bundle, target: env['relocated'].append((bundle, target)))
    monkeypatch.setattr(relocate, 'newer_installed', lambda target, version: False)
    monkeypatch.setattr(relocate, 'is_running', lambda target: False)
    monkeypatch.setattr(relocate, 'find_bundles', lambda: ['/Users/me/Downloads/X.app', '/Users/me/Desktop/X.app'])
    monkeypatch.setattr(relocate, 'old_copies', lambda paths, me, version: list(paths))

    def set_bundle(bundle):
        monkeypatch.setattr(updater, 'running_bundle_path', lambda: bundle)

    env['set_bundle'] = set_bundle
    env['trash'] = lambda path: env['trashed'].append(path) or path != '/Users/me/Desktop/X.app'
    return env


def test_prepare_installation_skips_source_run(qapp, install_env, dialogs):
    from mde import update_ui

    install_env['set_bundle'](None)
    assert update_ui.prepare_installation(QWidget(), 'X', ['app'], log_file='app.log', trash=install_env['trash'])
    assert install_env['relocated'] == [] and install_env['trashed'] == [] and dialogs == []


def test_prepare_installation_relocates_from_other_location(qapp, install_env, dialogs):
    from mde import update_ui

    install_env['set_bundle']('/Volumes/INFX/X.app')
    assert not update_ui.prepare_installation(QWidget(), 'X', ['app'], log_file='app.log', trash=install_env['trash'])
    assert install_env['relocated'] == [('/Volumes/INFX/X.app', '/Applications/X.app')]
    assert install_env['trashed'] == []


def test_prepare_installation_does_not_relocate_twice(qapp, install_env, dialogs):
    from mde import update_ui

    install_env['set_bundle']('/private/var/folders/T/AppTranslocation/1/d/X.app')
    assert update_ui.prepare_installation(
        QWidget(), 'X', ['app', '--relocated'], log_file='app.log', trash=install_env['trash']
    )
    assert install_env['relocated'] == [] and install_env['trashed'] == []


def test_prepare_installation_after_relocation_cleans_up_without_dialogs(qapp, install_env, dialogs, caplog):
    from mde import update_ui

    install_env['set_bundle']('/Applications/X.app')
    with caplog.at_level('INFO'):
        assert update_ui.prepare_installation(
            QWidget(), 'X', ['app', '--relocated'], log_file='app.log', trash=install_env['trash']
        )
    assert install_env['relocated'] == []
    assert install_env['trashed'] == ['/Users/me/Downloads/X.app', '/Users/me/Desktop/X.app']
    assert dialogs == []
    assert '/Applications/X.app' in caplog.text  # 설치 위치는 로그로 남깁니다.
    assert '/Users/me/Downloads/X.app' in caplog.text and '/Users/me/Desktop/X.app' in caplog.text


def test_prepare_installation_without_old_copies_is_silent(qapp, install_env, dialogs, monkeypatch):
    from mde import relocate, update_ui

    monkeypatch.setattr(relocate, 'old_copies', lambda paths, me, version: [])
    install_env['set_bundle']('/Applications/X.app')
    assert update_ui.prepare_installation(QWidget(), 'X', ['app'], log_file='app.log', trash=install_env['trash'])
    assert dialogs == []


@pytest.fixture
def error_boxes(monkeypatch):
    shown = []

    def fake_exec(box):
        shown.append(
            {
                'icon': box.icon(),
                'title': box.windowTitle(),
                'text': box.text(),
                'info': box.informativeText(),
                'detail': box.detailedText(),
            }
        )
        return 0

    monkeypatch.setattr(QMessageBox, 'exec', fake_exec)
    return shown


def _raise(exc):
    raise exc


def test_show_error_has_summary_trace_and_log_path(qapp, error_boxes, caplog):
    from mde import update_ui

    try:
        _raise(RuntimeError('boom'))
    except RuntimeError as exc:
        error = exc
    with caplog.at_level('ERROR'):
        update_ui.show_error(None, 'X', '시작하지 못했습니다.', error, '/logs/app.log')
    box = error_boxes[0]
    assert box['icon'] == QMessageBox.Icon.Critical
    assert '시작하지 못했습니다.' in box['text'] and 'boom' in box['text']
    assert '/logs/app.log' in box['info']
    assert 'Traceback' in box['detail'] and '_raise' in box['detail']
    assert '시작하지 못했습니다.' in caplog.text and '_raise' in caplog.text


def test_excepthook_shows_error_without_exiting(qapp, error_boxes):
    try:
        _raise(ValueError('slot failed'))
    except ValueError as exc:
        error = exc
    mde_app._excepthook(ValueError, error, error.__traceback__)
    assert len(error_boxes) == 1
    assert 'slot failed' in error_boxes[0]['text']
    assert str(mde_app.LOG_DIR / 'app.log') in error_boxes[0]['info']


def test_start_exits_with_1_when_window_fails(qapp, monkeypatch, error_boxes):
    monkeypatch.setattr(mde_app, 'MovieDurationExtender', lambda: _raise(RuntimeError('no window')))
    code, _refs = mde_app._start(['app'])
    assert code == 1
    assert 'no window' in error_boxes[0]['text']


def test_start_continues_when_startup_steps_fail(qapp, monkeypatch, settings_path, error_boxes):
    monkeypatch.setattr(mde_app, 'prepare_installation', lambda *a, **k: _raise(OSError('mdfind broke')))
    monkeypatch.setattr(mde_app.AutoUpdater, 'start', lambda self: _raise(RuntimeError('updater broke')))
    code, refs = mde_app._start(['app'])
    assert code is None
    texts = [box['text'] for box in error_boxes]
    assert any('mdfind broke' in t for t in texts) and any('updater broke' in t for t in texts)
    refs[0].close()


def test_start_returns_0_when_relaunching_elsewhere(qapp, monkeypatch, settings_path, error_boxes):
    monkeypatch.setattr(mde_app, 'prepare_installation', lambda *a, **k: False)
    code, refs = mde_app._start(['app'])
    assert code == 0
    assert error_boxes == []
    refs[0].close()


def test_prepare_installation_relocation_failure_shows_error_and_continues(
    qapp, install_env, dialogs, error_boxes, monkeypatch
):
    from mde import relocate, update_ui

    monkeypatch.setattr(relocate, 'newer_installed', lambda target, version: False)
    monkeypatch.setattr(relocate, 'relocate', lambda bundle, target: _raise(OSError('ditto failed')))
    install_env['set_bundle']('/Volumes/INFX/X.app')
    assert update_ui.prepare_installation(QWidget(), 'X', ['app'], log_file='app.log', trash=install_env['trash'])
    assert '응용 프로그램 폴더에 설치하지 못했습니다' in error_boxes[0]['text']
    assert 'ditto failed' in error_boxes[0]['detail']
    assert install_env['trashed'] == []


def test_prepare_installation_launches_newer_installed_copy(qapp, install_env, dialogs, monkeypatch):
    from mde import relocate, update_ui

    launched = []
    monkeypatch.setattr(relocate, 'newer_installed', lambda target, version: True)
    monkeypatch.setattr(relocate, 'launch', lambda target: launched.append(target))
    install_env['set_bundle']('/Volumes/INFX/X.app')
    assert not update_ui.prepare_installation(QWidget(), 'X', ['app'], log_file='app.log', trash=install_env['trash'])
    assert launched == ['/Applications/X.app']
    assert install_env['relocated'] == []


def test_prepare_installation_skips_cleanup_when_mdfind_fails(qapp, install_env, dialogs, monkeypatch, caplog):
    from mde import relocate, update_ui

    monkeypatch.setattr(relocate, 'find_bundles', lambda: _raise(OSError('mdfind missing')))
    install_env['set_bundle']('/Applications/X.app')
    with caplog.at_level('WARNING'):
        assert update_ui.prepare_installation(QWidget(), 'X', ['app'], log_file='app.log', trash=install_env['trash'])
    assert install_env['trashed'] == [] and dialogs == []
    assert 'mdfind missing' in caplog.text


def test_prepare_installation_activates_running_installed_copy(qapp, install_env, dialogs, monkeypatch):
    from mde import relocate, update_ui

    activated, launched = [], []
    monkeypatch.setattr(relocate, 'is_running', lambda target: True)
    monkeypatch.setattr(relocate, 'activate', lambda target: activated.append(target))
    monkeypatch.setattr(relocate, 'newer_installed', lambda target, version: _raise(AssertionError('not reached')))
    monkeypatch.setattr(relocate, 'launch', lambda target: launched.append(target))
    install_env['set_bundle']('/Volumes/INFX/X.app')
    assert not update_ui.prepare_installation(QWidget(), 'X', ['app'], log_file='app.log', trash=install_env['trash'])
    assert activated == ['/Applications/X.app']
    assert launched == [] and install_env['relocated'] == []


def test_prepare_installation_running_check_failure_shows_error(qapp, install_env, dialogs, error_boxes, monkeypatch):
    from mde import relocate, update_ui

    monkeypatch.setattr(relocate, 'is_running', lambda target: _raise(OSError('ps failed')))
    install_env['set_bundle']('/Volumes/INFX/X.app')
    assert update_ui.prepare_installation(QWidget(), 'X', ['app'], log_file='app.log', trash=install_env['trash'])
    assert '응용 프로그램 폴더에 설치하지 못했습니다' in error_boxes[0]['text']
    assert 'ps failed' in error_boxes[0]['detail']
    assert install_env['relocated'] == []


def test_update_button_is_in_bottom_row_and_disabled_while_running(window):
    btn = window.update_btn
    assert btn.text() == '업데이트 확인'
    assert btn.minimumHeight() == 36
    assert btn.styleSheet() == ''
    layout = window.start_btn.parentWidget().layout()
    row = next(
        layout.itemAt(i).layout()
        for i in range(layout.count())
        if layout.itemAt(i).layout() is not None and layout.itemAt(i).layout().indexOf(window.start_btn) >= 0
    )
    assert row.indexOf(btn) == row.indexOf(window.start_btn) - 1
    window._set_controls_enabled(False)
    assert not btn.isEnabled()
    window._set_controls_enabled(True)
    assert btn.isEnabled()


def test_start_connects_update_button_to_manual_check(qapp, monkeypatch, settings_path, error_boxes):
    monkeypatch.setattr(mde_app, 'prepare_installation', lambda *a, **k: True)
    monkeypatch.setattr(mde_app.AutoUpdater, 'start', lambda self: None)
    checked = []
    monkeypatch.setattr(mde_app.AutoUpdater, 'check_now', lambda self: checked.append(self))
    code, refs = mde_app._start(['app'])
    assert code is None
    window, auto_updater = refs[0], refs[1]
    window.update_btn.click()
    assert checked == [auto_updater]
    window.close()


def test_close_shortcut_closes_window(qapp, window):
    from PySide6.QtGui import QKeySequence, QShortcut

    close_key = QKeySequence(QKeySequence.StandardKey.Close)
    shortcuts = [s for s in window.findChildren(QShortcut) if s.key() == close_key]
    assert len(shortcuts) == 1
    window.show()
    assert window.isVisible()
    shortcuts[0].activated.emit()
    assert not window.isVisible()


def test_icon_path_points_to_repo_asset_in_dev(monkeypatch):
    monkeypatch.setattr(mde_app.sys, 'frozen', False, raising=False)
    path = mde_app._icon_path()
    assert path.name == 'icon.png' and path.parent.name == 'assets'
    assert path.is_file()


def test_icon_path_uses_bundle_dir_when_frozen(monkeypatch, tmp_path):
    monkeypatch.setattr(mde_app.sys, 'frozen', True, raising=False)
    monkeypatch.setattr(mde_app.sys, '_MEIPASS', str(tmp_path), raising=False)
    assert mde_app._icon_path() == tmp_path / 'assets' / 'icon.png'


def test_banner_shows_app_icon_left_of_title(window):
    icon = window.banner_icon
    pixmap = icon.pixmap()
    assert not pixmap.isNull()
    logical = pixmap.deviceIndependentSize()
    assert 44 <= logical.width() <= 48 and 44 <= logical.height() <= 48
    row = window.layout().itemAt(0).layout()
    assert row.indexOf(icon) == 0


# ----------------------------------------------------------------------
# ORG 맞춤 (ShotGrid 로그인·조회)
# ----------------------------------------------------------------------

ORG = mde_app.OrgInfo('NAM_0010', 'NAM_0010_org_v003', 1001, 1125, 24.0)


@pytest.fixture
def shotgrid_env(monkeypatch):
    """브라우저 승인·ShotGrid 접속·조회를 가짜로 바꿉니다. 실제 ShotGrid 와 브라우저는 쓰지 않습니다.

    poll_results 에 넣은 값을 폴링마다 차례로 돌려주고(예외면 raise), 다 쓰면 승인 전(None)을 돌려줍니다.
    """
    env = {
        'requests': 0, 'polls': [], 'connect': [], 'lookups': [], 'opened': [], 'result': ORG,
        'request_error': None, 'connect_error': None,
        'poll_results': [None, mde_app.shotgrid.AppSession('artist', 'TOKEN')],
    }

    def fake_request():
        env['requests'] += 1
        if env['request_error'] is not None:
            raise env['request_error']
        return mde_app.shotgrid.AppSessionRequest('req-1', 'https://infx.shotgrid.autodesk.com/approve/req-1')

    def fake_poll(request_id):
        env['polls'].append(request_id)
        result = env['poll_results'].pop(0) if env['poll_results'] else None
        if isinstance(result, Exception):
            raise result
        return result

    def fake_connect(token):
        env['connect'].append(token)
        if env['connect_error'] is not None:
            raise env['connect_error']
        return 'SG'

    def fake_find(sg, path):
        env['lookups'].append(('path', sg, path))
        if isinstance(env['result'], Exception):
            raise env['result']
        return env['result']

    def fake_find_by_code(sg, shot_code):
        env['lookups'].append(('code', sg, shot_code))
        return ORG

    monkeypatch.setattr(mde_app, 'LOGIN_POLL_SECONDS', 0.01)
    monkeypatch.setattr(mde_app, 'LOGIN_TIMEOUT_SECONDS', 5.0)
    monkeypatch.setattr(mde_app.shotgrid, 'request_app_session', fake_request)
    monkeypatch.setattr(mde_app.shotgrid, 'poll_app_session', fake_poll)
    monkeypatch.setattr(mde_app.shotgrid, 'connect_with_token', fake_connect)
    monkeypatch.setattr(mde_app.shotgrid, 'find_org_info', fake_find)
    monkeypatch.setattr(mde_app.shotgrid, 'find_org_info_by_shot_code', fake_find_by_code)
    monkeypatch.setattr(mde_app.QDesktopServices, 'openUrl', lambda url: env['opened'].append(url.toString()))
    return env


def _browser_login(qapp, window):
    """로그인 창에서 '브라우저에서 로그인'을 누르고 승인될 때까지 기다립니다."""
    if window._login_dialog is None:
        window._login()
    dialog = window._login_dialog
    dialog.login_btn.click()
    _wait_for(qapp, lambda: window._sg is not None)
    return dialog


def _org_button(window, row=0):
    return window.table.cellWidget(row, window.COL_ORG)


def test_org_column_shows_login_before_login(window, tmp_path, shotgrid_env):
    _make_sequence(tmp_path)
    window._add_paths([str(tmp_path)])
    headers = [window.table.horizontalHeaderItem(i).text() for i in range(window.table.columnCount())]
    assert headers == ['입력', '원본', 'ORG', '결과', '출력', '상태']
    button = _org_button(window)
    assert button.text() == '로그인' and button.isEnabled()
    assert shotgrid_env['requests'] == 0 and shotgrid_env['lookups'] == []
    assert window.table.textElideMode() == mde_app.Qt.TextElideMode.ElideLeft
    assert window.remove_btn.styleSheet() == window.clear_btn.styleSheet() == mde_app.DANGER_BUTTON_STYLE
    assert window.apply_target_btn.styleSheet() == mde_app.APPLY_BUTTON_STYLE


def test_login_then_lookup_and_apply_org(qapp, window, tmp_path, shotgrid_env, settings_path):
    _make_sequence(tmp_path)
    window._add_paths([str(tmp_path)])
    _org_button(window).click()
    dialog = window._login_dialog
    assert dialog.isVisible()
    _browser_login(qapp, window)
    assert shotgrid_env['opened'] == ['https://infx.shotgrid.autodesk.com/approve/req-1']
    assert shotgrid_env['polls'] == ['req-1', 'req-1']
    assert shotgrid_env['connect'] == ['TOKEN']
    assert not dialog.isVisible() and window._login_dialog is None
    _wait_for(qapp, lambda: _org_button(window).text() == 'ORG 125f')
    assert shotgrid_env['lookups'] == [('path', 'SG', window._rows[0].info.path)]
    # 로그아웃할 때까지 유지하도록 session token 을 저장합니다.
    assert mde_app._settings().value('shotgrid/session_token') == 'TOKEN'

    _org_button(window).click()
    state = window._rows[0]
    assert state.org_fit
    assert _org_button(window).text() == 'ORG 125f · 적용'
    assert _org_button(window).styleSheet() == mde_app.ORG_APPLIED_BUTTON_STYLE
    assert window.table.item(0, window.COL_RESULT).text() == 'PNG · ORG 125f · 24fps · 원본 크기'
    assert state.output_path == str(tmp_path / 'shot_org125f' / 'shot.%04d.png')
    assert _status(window) == '대기'

    window.table.selectRow(0)
    assert window.sg_login_label.text() == 'artist 로그인됨'
    assert window.frames_label.text().startswith('= ORG 125프레임 · 24fps')
    window.target_spin.setValue(12.0)
    assert not state.org_fit
    assert _org_button(window).text() == 'ORG 125f'


def test_rows_added_after_login_are_looked_up(qapp, window, tmp_path, shotgrid_env):
    _browser_login(qapp, window)
    _make_sequence(tmp_path)
    window._add_paths([str(tmp_path)])
    _wait_for(qapp, lambda: window._rows[0].org == ORG)


def test_not_found_row_accepts_shot_code(qapp, window, tmp_path, shotgrid_env, monkeypatch):
    from PySide6.QtWidgets import QInputDialog

    shotgrid_env['result'] = mde_app.MediaDurationError('파일 이름에서 ShotGrid 샷을 찾지 못했습니다.')
    _make_sequence(tmp_path)
    window._add_paths([str(tmp_path)])
    _browser_login(qapp, window)
    _wait_for(qapp, lambda: _org_button(window).text() == '없음')
    assert _org_button(window).isEnabled()
    assert '샷을 찾지 못했습니다' in _org_button(window).toolTip()

    monkeypatch.setattr(QInputDialog, 'getText', lambda *a, **k: (' NAM_0010 ', True))
    _org_button(window).click()
    _wait_for(qapp, lambda: window._rows[0].org == ORG)
    assert shotgrid_env['lookups'][-1] == ('code', 'SG', 'NAM_0010')


def test_start_passes_org_and_fps_mode_to_worker(qapp, window, tmp_path, shotgrid_env, monkeypatch):
    calls = []
    monkeypatch.setattr(mde_app, 'extend_media', lambda *a, **k: calls.append(k))
    _make_sequence(tmp_path)
    window._add_paths([str(tmp_path)])
    _browser_login(qapp, window)
    _wait_for(qapp, lambda: window._rows[0].org == ORG)
    window.table.selectRow(0)
    window.org_length_btn.click()
    window.fps_mode_combo.setCurrentIndex(window.fps_mode_combo.findData(mde_app.FPS_MODE_TIME))
    monkeypatch.setattr(window, '_confirm_org_compare_skipped', lambda: True)
    window._start()
    _wait_until_idle(qapp, window)
    assert calls == [{'resize': None, 'org': ORG, 'fps_mode': mde_app.FPS_MODE_TIME}]


def _org_ready_window(qapp, window, tmp_path, monkeypatch):
    """ORG 를 찾은 항목 하나가 있는 상태로 만들고, 실제 변환은 가짜로 바꿉니다."""
    calls = []
    monkeypatch.setattr(mde_app, 'extend_media', lambda *a, **k: calls.append(k))
    _make_sequence(tmp_path)
    window._add_paths([str(tmp_path)])
    _browser_login(qapp, window)
    _wait_for(qapp, lambda: window._rows[0].org == ORG)
    return calls


def test_start_with_org_asks_once_before_converting(qapp, window, tmp_path, shotgrid_env, monkeypatch):
    calls = _org_ready_window(qapp, window, tmp_path, monkeypatch)
    asked = []
    monkeypatch.setattr(window, '_confirm_org_compare_skipped', lambda: asked.append(1) or True)
    window._start()
    _wait_until_idle(qapp, window)
    assert asked == [1] and len(calls) == 1
    # 같은 실행에서는 다시 묻지 않습니다.
    window._start()
    _wait_until_idle(qapp, window)
    assert asked == [1] and len(calls) == 2


def test_start_with_org_cancel_does_not_start(qapp, window, tmp_path, shotgrid_env, monkeypatch):
    calls = _org_ready_window(qapp, window, tmp_path, monkeypatch)
    asked = []
    monkeypatch.setattr(window, '_confirm_org_compare_skipped', lambda: asked.append(1) or False)
    window._start()
    assert not window._is_running()
    assert calls == [] and _status(window) == '대기'
    assert window.messages == []
    # 취소했으면 다음 시작 때 다시 묻습니다.
    window._start()
    assert asked == [1, 1] and calls == []


def test_start_with_org_cancel_keeps_previous_status(qapp, window, tmp_path, shotgrid_env, monkeypatch):
    _org_ready_window(qapp, window, tmp_path, monkeypatch)
    monkeypatch.setattr(window, '_confirm_org_compare_skipped', lambda: False)
    window._set_status(0, mde_app.STATUS_DONE)
    window._start()
    assert _status(window) == mde_app.STATUS_DONE


def test_start_with_org_but_no_jobs_does_not_ask(qapp, window, tmp_path, shotgrid_env, monkeypatch):
    calls = _org_ready_window(qapp, window, tmp_path, monkeypatch)
    monkeypatch.setattr(window, '_confirm_org_compare_skipped', lambda: pytest.fail('작업이 없으면 묻지 않습니다.'))
    window._rows[0].output_path = ''
    window._start()
    assert calls == [] and not window._is_running()
    assert window._org_compare_notice_acked is False


def test_start_without_org_does_not_ask(qapp, window, tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(mde_app, 'extend_media', lambda *a, **k: calls.append(k))
    monkeypatch.setattr(window, '_confirm_org_compare_skipped', lambda: pytest.fail('ORG 항목이 없으면 묻지 않습니다.'))
    _make_sequence(tmp_path)
    window._add_paths([str(tmp_path)])
    window._start()
    _wait_until_idle(qapp, window)
    assert len(calls) == 1


@pytest.mark.parametrize('choice, expected', [('확인하고 진행', True), ('취소', False)])
def test_org_compare_notice_box(qapp, window, monkeypatch, choice, expected):
    shown = []

    def fake_exec(box):
        buttons = {button.text(): button for button in box.buttons()}
        shown.append({'text': box.text(), 'buttons': sorted(buttons), 'title': box.windowTitle()})
        buttons[choice].click()
        return 0

    monkeypatch.setattr(QMessageBox, 'exec', fake_exec)
    assert window._confirm_org_compare_skipped() is expected
    box = shown[0]
    assert box['title'] == mde_app.APP_NAME
    assert box['buttons'] == sorted(['확인하고 진행', '취소'])
    assert 'ORG와 비교' in box['text'] and '건너뛰고' in box['text'] and 'Media Duration Extender' in box['text']


def test_login_dialog_waits_for_browser_without_blocking(qapp, window, shotgrid_env):
    shotgrid_env['poll_results'] = []
    window._login()
    dialog = window._login_dialog
    assert dialog.login_btn.text() == '브라우저에서 로그인'
    assert not hasattr(dialog, 'remember_check')
    dialog.login_btn.click()
    assert not dialog.login_btn.isEnabled()
    assert dialog.status_label.text() == '브라우저에서 승인해 주세요…'
    _wait_for(qapp, lambda: len(shotgrid_env['polls']) >= 3)
    assert window._sg is None and dialog.isVisible()


def test_login_timeout_is_shown_in_dialog_without_popup(qapp, window, shotgrid_env, monkeypatch):
    monkeypatch.setattr(mde_app, 'LOGIN_TIMEOUT_SECONDS', 0.05)
    shotgrid_env['poll_results'] = []
    window._login()
    dialog = window._login_dialog
    dialog.login_btn.click()
    _wait_for(qapp, lambda: dialog.login_btn.isEnabled())
    assert '시간이 지났습니다' in dialog.status_label.text()
    assert window._sg is None and dialog.isVisible() and window.messages == []


@pytest.mark.parametrize(
    'where, error, expected',
    [
        ('request', mde_app.shotgrid.ShotGridLoginError('브라우저 승인 로그인이 꺼져 있습니다.'), '꺼져 있습니다'),
        ('request', OSError('network down'), 'network down'),
        ('poll', mde_app.shotgrid.ShotGridLoginError('거부되었거나 만료되었습니다.'), '거부되었거나 만료되었습니다.'),
    ],
)
def test_login_failure_is_shown_in_dialog(qapp, window, shotgrid_env, where, error, expected):
    if where == 'request':
        shotgrid_env['request_error'] = error
    else:
        shotgrid_env['poll_results'] = [error]
    window._login()
    dialog = window._login_dialog
    dialog.login_btn.click()
    _wait_for(qapp, lambda: expected in dialog.status_label.text())
    assert dialog.login_btn.isEnabled() and dialog.isVisible()
    assert window._sg is None and window.messages == []

    # 다시 누르면 새 요청으로 로그인할 수 있습니다.
    shotgrid_env['request_error'] = None
    shotgrid_env['poll_results'] = [mde_app.shotgrid.AppSession('artist', 'TOKEN')]
    _browser_login(qapp, window)
    assert window._sg == 'SG'


def test_closing_login_dialog_stops_polling(qapp, window, shotgrid_env):
    import time

    shotgrid_env['poll_results'] = []
    window._login()
    dialog = window._login_dialog
    dialog.login_btn.click()
    _wait_for(qapp, lambda: shotgrid_env['polls'])
    closed = []
    window.close = lambda: closed.append(True)
    dialog.reject()
    assert not dialog.isVisible() and window._login_dialog is None
    # 로그인은 필수라서 로그인 창을 닫으면 앱(메인 창)도 닫습니다.
    assert closed == [True]
    time.sleep(0.05)
    count = len(shotgrid_env['polls'])
    time.sleep(0.1)
    qapp.processEvents()
    assert len(shotgrid_env['polls']) == count
    assert window._sg is None


def test_login_saves_token_and_restores_on_start(qapp, window, shotgrid_env):
    _browser_login(qapp, window)
    settings = mde_app._settings()
    assert settings.value('shotgrid/login') == 'artist'
    assert settings.value('shotgrid/session_token') == 'TOKEN'

    restarted = mde_app.MovieDurationExtender()
    try:
        restarted.start_shotgrid_login()
        _wait_for(qapp, lambda: restarted._sg == 'SG')
        assert shotgrid_env['connect'] == ['TOKEN', 'TOKEN']
        assert restarted._login_dialog is None
        assert restarted.sg_login_label.text() == 'artist 로그인됨'
    finally:
        restarted.close()


def test_start_with_expired_token_clears_it_and_shows_login(qapp, window, shotgrid_env):
    settings = mde_app._settings()
    settings.setValue('shotgrid/login', 'artist')
    settings.setValue('shotgrid/session_token', 'OLD')
    shotgrid_env['connect_error'] = mde_app.shotgrid.AuthenticationFault('expired')
    window.start_shotgrid_login()
    _wait_for(qapp, lambda: window._login_dialog is not None)
    assert window._login_dialog.isVisible() and window._sg is None
    assert shotgrid_env['connect'] == ['OLD']
    assert mde_app._settings().value('shotgrid/session_token') is None
    assert window._login_dialog.status_label.text() == mde_app.LOGIN_EXPIRED_TEXT


def test_start_with_network_error_keeps_saved_token(qapp, window, shotgrid_env):
    settings = mde_app._settings()
    settings.setValue('shotgrid/login', 'artist')
    settings.setValue('shotgrid/session_token', 'OLD')
    shotgrid_env['connect_error'] = OSError('network down')
    window.start_shotgrid_login()
    _wait_for(qapp, lambda: window._login_dialog is not None)
    assert window._login_dialog.isVisible() and window._sg is None
    assert 'network down' in window._login_dialog.status_label.text()
    # 인증 오류가 아니면 저장된 로그인을 지우지 않습니다.
    assert mde_app._settings().value('shotgrid/session_token') == 'OLD'
    assert mde_app._settings().value('shotgrid/login') == 'artist'


def test_start_without_token_shows_login(qapp, window, shotgrid_env):
    window.start_shotgrid_login()
    assert window._login_dialog is not None and window._login_dialog.isVisible()
    assert shotgrid_env['connect'] == [] and shotgrid_env['requests'] == 0
    # 건너뛰기 버튼은 없습니다.
    assert not hasattr(window._login_dialog, 'skip_btn')


def test_logout_reopens_login_dialog(qapp, window, shotgrid_env):
    _browser_login(qapp, window)
    assert window._login_dialog is None
    window._logout()
    assert window._sg is None
    assert window._login_dialog is not None and window._login_dialog.isVisible()


def test_closing_main_window_with_login_dialog_does_not_recurse(qapp, shotgrid_env):
    window = mde_app.MovieDurationExtender()
    window._login()
    dialog = window._login_dialog
    window.close()
    assert not dialog.isVisible() and window._login_dialog is None


def test_logout_resets_org_and_saved_login(qapp, window, tmp_path, shotgrid_env):
    _make_sequence(tmp_path)
    window._add_paths([str(tmp_path)])
    _browser_login(qapp, window)
    _wait_for(qapp, lambda: window._rows[0].org == ORG)
    _org_button(window).click()
    window.table.selectRow(0)
    assert window.sg_login_btn.isHidden() and not window.sg_logout_btn.isHidden()

    window.sg_logout_btn.click()
    state = window._rows[0]
    assert window._sg is None
    assert state.org is None and not state.org_fit and state.org_status == mde_app.ORG_LOGIN_TEXT
    assert _org_button(window).text() == '로그인'
    # ORG 맞춤만 풀고 목표 길이는 ORG 길이(초)로 둡니다.
    assert window.table.item(0, window.COL_RESULT).text() == 'PNG · 5.208초 · 원본 크기'
    assert window.sg_login_label.text() == 'ShotGrid 로그인 전'
    assert not window.sg_login_btn.isHidden() and window.sg_logout_btn.isHidden()
    settings = mde_app._settings()
    assert settings.value('shotgrid/session_token') is None and settings.value('shotgrid/login') is None


def test_expired_token_during_lookup_logs_out(qapp, window, tmp_path, shotgrid_env):
    _make_sequence(tmp_path)
    window._add_paths([str(tmp_path)])
    shotgrid_env['result'] = mde_app.shotgrid.AuthenticationFault('expired')
    _browser_login(qapp, window)
    _wait_for(qapp, lambda: window._sg is None)
    assert window.sg_login_label.text() == '로그인이 만료되었습니다. 다시 로그인해 주세요.'
    assert _org_button(window).text() == '로그인'
    assert mde_app._settings().value('shotgrid/session_token') is None
    assert window.messages == []
