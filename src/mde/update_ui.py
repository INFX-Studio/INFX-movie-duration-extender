"""자동 업데이트와 macOS 설치 위치 정리 흐름 (PySide6).

패키징된 앱으로 실행 중일 때만 동작합니다.
새 릴리즈가 있으면 진행 창을 띄우고 배포 파일을 받은 뒤, 헬퍼 스크립트를 실행하고 앱을 종료합니다.
시작 시 자동 확인은 네트워크 오류 등으로 실패하면 로그만 남기고 현재 버전으로 계속 실행합니다.
메뉴의 수동 확인은 결과와 실패 원인을 메시지 창으로 알려 줍니다.
"""

from __future__ import annotations

import logging
import traceback
from collections.abc import Callable

from PySide6.QtCore import QFile, QObject, Qt, QThread, Signal
from PySide6.QtWidgets import QApplication, QMessageBox, QProgressDialog, QWidget

from . import __version__, relocate, updater

log = logging.getLogger(__name__)


def show_error(parent: QWidget | None, title: str, summary: str, exc: BaseException, log_file: str) -> None:
    """오류를 로그에 남기고, 요약·예외 메시지·전체 stack trace 를 담은 오류창을 표시합니다."""
    trace = ''.join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    log.error('%s\n%s', summary, trace)
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Critical)
    box.setWindowTitle(title)
    box.setText(f'{summary}\n\n{exc}')
    box.setInformativeText(f'자세한 내용은 로그 파일을 확인해 주세요.\n{log_file}')
    box.setDetailedText(trace)
    box.exec()


class _CheckWorker(QObject):
    found = Signal(object)  # ReleaseInfo
    latest = Signal()
    failed = Signal(str)
    done = Signal()

    def run(self) -> None:
        try:
            info = updater.check_for_update(__version__)
        except Exception as exc:  # noqa: BLE001 - 업데이트 확인 실패는 앱 실행을 막지 않습니다.
            log.info('업데이트 확인 실패: %s', exc)
            self.failed.emit(str(exc))
        else:
            if info is None:
                self.latest.emit()
            else:
                self.found.emit(info)
        self.done.emit()


class _DownloadWorker(QObject):
    progress = Signal(int, int)
    ready = Signal(str)  # 헬퍼 스크립트 경로
    failed = Signal(str, bool)  # 메시지, 사용자에게 표시 여부

    def __init__(self, info: updater.ReleaseInfo, app_path: str) -> None:
        super().__init__()
        self._info = info
        self._app_path = app_path

    def run(self) -> None:
        try:
            script = updater.download_and_prepare(self._info, self._app_path, self.progress.emit)
        except updater.UpdateError as exc:
            self.failed.emit(str(exc), True)
            return
        except Exception as exc:  # noqa: BLE001 - 네트워크 오류 등은 조용히 건너뜁니다.
            self.failed.emit(str(exc), False)
            return
        self.ready.emit(script)


class AutoUpdater(QObject):
    """메인 윈도우가 떠 있는 동안 백그라운드로 확인하고, 새 버전이 있으면 모달 진행 창으로 적용합니다.

    `start` 는 시작 시 자동 확인, `check_now` 는 메뉴에서 부르는 수동 확인입니다.
    """

    def __init__(self, parent: QWidget, app_name: str, is_busy: Callable[[], bool] = lambda: False) -> None:
        super().__init__(parent)
        self._parent = parent
        self._app_name = app_name
        self._is_busy = is_busy
        self._thread: QThread | None = None
        self._worker: QObject | None = None
        self._dialog: QProgressDialog | None = None
        self._active = False
        self._manual = False

    def is_active(self) -> bool:
        """업데이트 확인 또는 다운로드가 진행 중인지 돌려줍니다."""
        return self._active

    def start(self) -> None:
        app_path = updater.installed_app_path()
        if app_path is None:
            log.info('패키징된 앱이 아니므로 업데이트 확인을 건너뜁니다.')
            return
        self._begin_check(app_path, manual=False)

    def check_now(self) -> None:
        """'업데이트 확인…' 메뉴: 직접 확인하고 새 버전이 있으면 업데이트까지 진행합니다."""
        app_path = updater.installed_app_path()
        if app_path is None:
            QMessageBox.information(
                self._parent, self._app_name, '패키징된 앱이 아니므로 업데이트를 확인할 수 없습니다.'
            )
            return
        if self._is_busy():
            QMessageBox.information(
                self._parent, self._app_name, '변환 작업 중입니다. 작업이 끝난 뒤 다시 시도해 주세요.'
            )
            return
        if self._active:
            return
        self._begin_check(app_path, manual=True)

    def _begin_check(self, app_path: str, manual: bool) -> None:
        self._app_path = app_path
        self._active = True
        self._manual = manual
        worker = _CheckWorker()
        worker.found.connect(self._on_found)
        worker.latest.connect(self._on_latest)
        worker.failed.connect(self._on_check_failed)
        self._run_in_thread(worker, worker.done)

    def _on_latest(self) -> None:
        self._active = False
        if self._manual:
            QMessageBox.information(self._parent, self._app_name, f'최신 버전입니다. (현재 {__version__})')

    def _on_check_failed(self, message: str) -> None:
        self._active = False
        if self._manual:
            QMessageBox.warning(self._parent, self._app_name, f'업데이트를 확인하지 못했습니다.\n{message}')

    def _run_in_thread(self, worker: QObject, finished_signal: Signal) -> None:
        thread = QThread(self)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        finished_signal.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        self._thread, self._worker = thread, worker
        thread.start()

    def _on_found(self, info: updater.ReleaseInfo) -> None:
        log.info('새 버전 %s 발견 (현재 %s). 업데이트를 시작합니다.', info.tag, __version__)
        dialog = QProgressDialog(f'새 버전 {info.tag} 을(를) 내려받는 중입니다…', '', 0, 0, self._parent)
        dialog.setWindowTitle(f'{self._app_name} 업데이트')
        dialog.setWindowModality(Qt.WindowModality.ApplicationModal)
        dialog.setCancelButton(None)
        dialog.setMinimumDuration(0)
        dialog.show()
        self._dialog = dialog

        worker = _DownloadWorker(info, self._app_path)
        worker.progress.connect(self._on_progress)
        worker.ready.connect(self._on_ready)
        worker.failed.connect(self._on_failed)
        self._run_in_thread(worker, worker.ready)
        worker.failed.connect(lambda *_: self._thread and self._thread.quit())

    def _on_progress(self, done: int, total: int) -> None:
        if self._dialog is None:
            return
        if total > 0:
            self._dialog.setRange(0, total)
            self._dialog.setValue(done)
            self._dialog.setLabelText(f'다운로드 중… {done // (1024 * 1024)} / {total // (1024 * 1024)} MB')

    def _on_ready(self, script_path: str) -> None:
        if self._dialog is not None:
            self._dialog.setLabelText('설치를 준비하고 있습니다. 앱을 다시 시작합니다…')
        log.info('업데이트 헬퍼 실행: %s', script_path)
        updater.launch_helper(script_path)
        QApplication.quit()

    def _on_failed(self, message: str, show: bool) -> None:
        log.warning('업데이트 실패, 현재 버전으로 계속 실행합니다: %s', message)
        self._active = False
        if self._dialog is not None:
            self._dialog.close()
            self._dialog = None
        if show or self._manual:
            QMessageBox.warning(self._parent, self._app_name, f'업데이트를 적용하지 못했습니다.\n{message}')


def prepare_installation(
    parent: QWidget,
    app_name: str,
    argv: list[str],
    log_file: str,
    trash: Callable[[str], bool] = lambda path: bool(QFile.moveToTrash(path)),
) -> bool:
    """macOS 첫 실행 시 설치 위치를 정리합니다. False 를 돌려주면 호출 측은 앱을 종료해야 합니다.

    - 정식 위치가 아니면 정식 위치로 복사한 사본을 다시 실행하고 False 를 돌려줍니다.
      정식 위치의 앱이 실행 중이면 덮어쓰지 않고 그 앱을 앞으로 가져옵니다.
      정식 위치에 더 높은 버전이 있으면 덮어쓰지 않고 그 앱을 실행합니다.
      옮기기에 실패하면 오류창을 표시하고 현재 위치에서 계속 실행합니다.
    - `--relocated` 로 다시 실행된 경우 옮기기를 반복하지 않고 설치 안내를 표시합니다.
    - 정식 위치에서 실행 중이면 다른 위치의 이전 버전 사본을 휴지통으로 옮깁니다.
      Spotlight 검색에 실패하면 정리를 건너뛰고 로그만 남깁니다.
    """
    bundle = updater.running_bundle_path()
    if bundle is None:
        return True
    relocated = relocate.RELOCATED_ARG in argv
    if not updater.is_canonical(bundle):
        if relocated:
            return True
        target = updater.mac_target_path(bundle)
        try:
            if relocate.is_running(target):
                log.info('%s 의 앱이 이미 실행 중이므로 덮어쓰지 않고 그 앱을 앞으로 가져옵니다.', target)
                relocate.activate(target)
            elif relocate.newer_installed(target, __version__):
                log.info('%s 에 더 높은 버전이 있으므로 그 앱을 실행합니다.', target)
                relocate.launch(target)
            else:
                log.info('정식 위치가 아니므로 %s 에서 %s 로 옮겨 다시 실행합니다.', bundle, target)
                relocate.relocate(bundle, target)
        except Exception as exc:  # noqa: BLE001 - 설치하지 못해도 현재 위치에서 계속 실행합니다.
            summary = '응용 프로그램 폴더에 설치하지 못했습니다. 현재 위치에서 실행합니다.'
            show_error(parent, app_name, summary, exc, log_file)
            return True
        return False
    if relocated:
        QMessageBox.information(
            parent, app_name, f'응용 프로그램 폴더에 설치했습니다.\n{bundle}\n\n앞으로는 이 위치의 앱을 실행해 주세요.'
        )
    try:
        found = relocate.find_bundles()
    except Exception:  # 이전 버전 정리는 앱 사용에 필요하지 않습니다.
        log.warning('Spotlight 로 다른 사본을 찾지 못해 이전 버전 정리를 건너뜁니다.', exc_info=True)
        return True
    copies = relocate.old_copies(found, bundle, __version__)
    moved, failed = relocate.move_to_trash(copies, trash)
    for path in moved:
        log.info('이전 버전을 휴지통으로 옮겼습니다: %s', path)
    for path in failed:
        log.warning('이전 버전을 휴지통으로 옮기지 못했습니다: %s', path)
    if moved:
        QMessageBox.information(parent, app_name, f'이전 버전 {len(moved)}개를 휴지통으로 옮겼습니다.')
    return True
