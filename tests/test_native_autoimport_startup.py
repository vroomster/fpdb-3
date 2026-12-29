"""Exercise the desktop HUD tab and its real Qt checkbox without a user database."""

import importlib.machinery
import importlib.util
import os
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QApplication, QMainWindow, QTabWidget

from fpdb_3_legacy import ConfigInitializer, GuiAutoImport, Options


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def desktop(app, monkeypatch):
    assert app is not None
    # Loading the actual desktop module normally initializes the user's config.
    # Prevent that startup side effect while exercising its real tab methods.
    path = Path(__file__).parents[1] / "fpdb_3_legacy" / "fpdb.pyw"
    monkeypatch.syspath_prepend(str(path.parent))
    loader = importlib.machinery.SourceFileLoader("wave2_desktop", str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    options = SimpleNamespace(autoimport=False, log_level="EMPTY")
    with (
        patch.object(ConfigInitializer, "ensure_config_initialized"),
        patch.object(Options, "fpdb_options", return_value=(options, [])),
        patch("loggingFpdb.setup_logging"),
    ):
        loader.exec_module(module)

    class Desktop(module.fpdb):
        def __init__(self):
            QMainWindow.__init__(self)
            self.nb = QTabWidget()
            self.nb_tab_names = []
            self.threads = []
            self.settings = {
                "db-host": "localhost",
                "db-user": "test",
                "db-password": "",
                "db-databaseName": "test",
                "global_lock": MagicMock(),
            }
            self.settings["global_lock"].acquire.return_value = True
            self.config = MagicMock()
            self.config.get_import_parameters.return_value = {"interval": "5"}
            self.config.get_auto_import_intervals.return_value = (5, 60)
            self.config.set_auto_import_intervals.side_effect = lambda with_hud=5, without_hud=60: (
                with_hud,
                without_hud,
            )
            self.sql = None

    window = Desktop()

    owner = {"note": None}

    def launch_hud(tab):
        process = MagicMock()
        process.poll.return_value = None

        def ended(*_args, **_kwargs):
            process.poll.return_value = 0

        process.wait.side_effect = ended
        tab.pipe_to_hud = process
        owner["note"] = f"pid={id(process)} session={GuiAutoImport.session_id()!r} role='hud'"

    with (
        patch.object(GuiAutoImport.Importer, "Importer", return_value=MagicMock()),
        patch.object(GuiAutoImport.GuiAutoImport, "_setup_config_observer"),
        patch.object(GuiAutoImport.GuiAutoImport, "updatePaths"),
        patch.object(GuiAutoImport.GuiAutoImport, "start_swc_native_capture"),
        patch.object(GuiAutoImport.GuiAutoImport, "_launch_hud", autospec=True, side_effect=launch_hud) as launch,
        patch.object(GuiAutoImport, "AutoImportThread", FakeImportThread),
        patch.object(GuiAutoImport, "read_lock_owner", side_effect=lambda *_a: owner["note"]),
    ):
        yield window, options, launch
        for tab in window.threads:
            if isinstance(tab, GuiAutoImport.GuiAutoImport):
                tab.shutdown_workers()
        window.hide()
        window.deleteLater()


class FakeImportThread(QThread):
    finished = Signal()
    error = Signal(str)
    db_offline = Signal(str)
    storage_fault = Signal(str)
    starts = 0

    def __init__(self, *args, **kwargs):
        super().__init__()

    def start(self):
        type(self).starts += 1


def test_desktop_start_is_one_shot_and_manual_stop_is_respected(desktop):
    window, options, launch = desktop
    FakeImportThread.starts = 0
    window.tab_auto_import(None)
    tab = window.threads[0]
    lock = window.settings["global_lock"]
    assert not tab.startButton.isChecked()
    lock.acquire.assert_not_called()
    launch.assert_not_called()

    options.autoimport = True
    # Reopening an existing tab must not create another importer.
    window.tab_auto_import(None)
    assert len(window.threads) == 1
    assert tab.startButton.isChecked()
    assert tab.doAutoImportBool
    assert tab.importtimer.isActive()
    assert FakeImportThread.starts == 1
    lock.acquire.assert_called_once_with(wait=False, source="AutoImport")
    launch.assert_called_once()
    timer = tab.importtimer
    tab.startButton.setChecked(True)
    window.tab_auto_import(None)
    assert tab.importtimer is timer
    assert FakeImportThread.starts == 1
    tab.startButton.setChecked(False)
    assert not timer.isActive()
    lock.release.assert_called_once()
    window.tab_auto_import(None)
    assert not tab.startButton.isChecked()
    assert FakeImportThread.starts == 1


def test_busy_lock_is_retryable_and_never_released(desktop):
    window, options, launch = desktop
    lock = window.settings["global_lock"]
    lock.acquire.return_value = False
    options.autoimport = True
    window.tab_auto_import(None)
    tab = window.threads[0]
    assert not options.autoimport
    assert not tab.startButton.isChecked()
    assert not tab.doAutoImportBool
    assert tab.importtimer is None
    assert "Global lock not available" in tab.textview.toPlainText()
    lock.release.assert_not_called()
    launch.assert_not_called()

    lock.acquire.return_value = True
    tab.startButton.setChecked(True)
    assert tab.doAutoImportBool
    tab.startButton.setChecked(False)
    lock.release.assert_called_once()


@pytest.mark.skipif(sys.platform == "win32", reason="requires POSIX flock")
def test_busy_real_lock_preserves_owner_and_manual_retry(desktop, tmp_path, monkeypatch):
    from fpdb_3_legacy import interlocks

    monkeypatch.setattr(interlocks, "LOCK_FILE_DIRECTORY", str(tmp_path))
    monkeypatch.setattr(interlocks, "owner_file_path", lambda name: str(tmp_path / f"{name}.owner"))
    owner = interlocks.InterProcessLockFcntl("wave2-desktop")
    contender = interlocks.InterProcessLockFcntl("wave2-desktop")
    window, options, _ = desktop
    window.settings["global_lock"] = contender
    assert owner.acquire("other importer")
    try:
        options.autoimport = True
        window.tab_auto_import(None)
        tab = window.threads[0]
        assert not tab.startButton.isChecked()
        assert interlocks.read_lock_owner(owner.name) == "other importer"
        owner.release()
        tab.startButton.setChecked(True)
        assert tab.doAutoImportBool
        assert interlocks.read_lock_owner(owner.name) == "AutoImport"
        tab.startButton.setChecked(False)
        assert interlocks.read_lock_owner(owner.name) is None
    finally:
        if owner._has_lock:
            owner.release()


def test_initial_flag_starts_once_even_if_initialization_repeats(desktop):
    window, options, launch = desktop
    FakeImportThread.starts = 0
    options.autoimport = True
    window.tab_auto_import(None)
    tab = window.threads[0]
    timer = tab.importtimer
    assert not options.autoimport
    options.autoimport = True
    window.tab_auto_import(None)
    assert not options.autoimport
    assert tab.startButton.isChecked()
    assert tab.importtimer is timer
    assert FakeImportThread.starts == 1
    window.settings["global_lock"].acquire.assert_called_once()
    launch.assert_called_once()


def test_startup_error_cleans_up_and_can_retry(desktop):
    window, options, _ = desktop
    options.autoimport = True
    with patch.object(GuiAutoImport.GuiAutoImport, "updatePaths", side_effect=ValueError("bad paths")):
        window.tab_auto_import(None)
    tab = window.threads[0]
    assert not tab.startButton.isChecked()
    assert not tab.doAutoImportBool
    assert tab.pipe_to_hud is None
    window.settings["global_lock"].release.assert_called_once()
    tab.startButton.setChecked(True)
    assert tab.doAutoImportBool


@pytest.mark.parametrize("error", [OSError("HUD unavailable"), RuntimeError("HUD unavailable")])
def test_failed_hud_launch_leaves_the_import_running_and_can_retry(desktop, error):
    window, options, launch = desktop
    working = launch.side_effect
    launch.side_effect = error
    options.autoimport = True
    window.tab_auto_import(None)
    tab = window.threads[0]
    assert tab.doAutoImportBool
    assert tab.importtimer.isActive()
    assert not tab.hudButton.isChecked()
    assert "HUD unavailable" in tab.textview.toPlainText()
    window.settings["global_lock"].release.assert_not_called()
    tab.importer.setCallHud.assert_called_with(False)

    launch.side_effect = working
    tab.hudButton.setChecked(True)
    assert tab.hud_is_running()
    tab._check_hud_process()
    tab.importer.setCallHud.assert_called_with(True)


@pytest.mark.parametrize(
    ("checked_before", "code", "said"),
    [(False, 7, "exited during startup with code 7"), (True, 7, "stopped unexpectedly"), (True, 0, "was closed")],
)
def test_a_hud_that_exits_unticks_its_control_and_leaves_the_import_running(desktop, checked_before, code, said):
    window, options, launch = desktop
    options.autoimport = True
    window.tab_auto_import(None)
    tab = window.threads[0]
    if checked_before:
        tab._check_hud_process()
        assert tab.hudButton.isChecked()
    tab.pipe_to_hud.poll.return_value = code
    tab._check_hud_process()
    assert said in tab.textview.toPlainText()
    assert not tab.hudButton.isChecked()
    assert tab.pipe_to_hud is None
    assert tab._hud_timer is None
    tab.importer.setCallHud.assert_called_with(False)
    assert tab.doAutoImportBool
    assert tab.importtimer.isActive()
    window.settings["global_lock"].release.assert_not_called()

    tab.hudButton.setChecked(True)
    assert launch.call_count == 2


def test_summary_failure_still_releases_resources_and_allows_retry(desktop):
    window, options, _ = desktop
    options.autoimport = True
    window.tab_auto_import(None)
    tab = window.threads[0]
    process = tab.pipe_to_hud
    lock = window.settings["global_lock"]
    tab.importer.autoSummaryGrab.side_effect = RuntimeError("summary read failed")
    tab.startButton.setChecked(False)
    lock.release.assert_called_once()
    process.terminate.assert_not_called()
    assert tab.pipe_to_hud is process
    assert not tab.doAutoImportBool
    assert tab.startButton.isEnabled()
    tab.importer.autoSummaryGrab.side_effect = None
    tab.startButton.setChecked(True)
    assert tab.doAutoImportBool


def test_hud_launch_preserves_argument_boundaries(tmp_path, monkeypatch):
    commands = []
    monkeypatch.setattr(
        GuiAutoImport.subprocess, "Popen", lambda command, **kwargs: commands.append(command) or MagicMock(pid=123)
    )
    tab = SimpleNamespace(
        config=SimpleNamespace(install_method="source"),
        settings={"cl_options": ["--autoimport", "--data-dir", str(tmp_path / "profile with spaces")]},
        _hud_base_path=lambda: str(Path(GuiAutoImport.__file__).parent),
    )
    GuiAutoImport.GuiAutoImport._launch_hud(tab)
    command = commands[0]
    assert command[-3:] == ["--autoimport", "--data-dir", str(tmp_path / "profile with spaces")]
    assert command[-4] == str(Path(GuiAutoImport.__file__).parent / "HUD_main.pyw")
    # Windows invokes the interpreter explicitly before the script.
    assert len(command) == (5 if sys.platform == "win32" else 4)


def test_the_import_and_the_hud_start_and_stop_on_their_own(desktop):
    window, _options, launch = desktop
    lock = window.settings["global_lock"]
    window.tab_auto_import(None)
    tab = window.threads[0]
    tab.importer.setCallHud.assert_called_once_with(False)

    tab.startButton.setChecked(True)
    launch.assert_not_called()
    assert tab.doAutoImportBool
    timer = tab.importtimer
    assert tab.hudStatusLabel.text() == "HUD off."

    tab.hudButton.setChecked(True)
    launch.assert_called_once()
    process = tab.pipe_to_hud
    tab._check_hud_process()
    tab.importer.setCallHud.assert_called_with(True)
    assert tab.importtimer is timer
    assert "Auto Import is off" not in tab.hudStatusLabel.text()

    tab.hudButton.setChecked(False)
    process.stdin.write.assert_called_once_with("quit\n")
    tab.importer.setCallHud.assert_called_with(False)
    assert not tab.hudButton.isEnabled()
    assert tab.hudStatusLabel.text() == "Stopping the HUD..."
    process.poll.return_value = 0
    tab._check_hud_process()
    process.terminate.assert_not_called()
    assert tab.hudButton.isEnabled()
    assert tab.importtimer is timer
    assert timer.isActive()
    lock.release.assert_not_called()

    tab.hudButton.setChecked(True)
    process = tab.pipe_to_hud
    tab.startButton.setChecked(False)
    process.terminate.assert_not_called()
    assert tab.hudButton.isChecked()
    lock.release.assert_called_once()
    assert "Auto Import is off" in tab.hudStatusLabel.text()

    tab.startButton.setChecked(True)
    assert launch.call_count == 2
    assert "Auto Import is off" not in tab.hudStatusLabel.text()


def test_hands_wait_until_the_launched_hud_owns_the_listener(desktop, monkeypatch):
    """Another fpdb's HUD may still hold the port, and would look the ids up in its own database."""
    window, _options, _launch = desktop
    window.tab_auto_import(None)
    tab = window.threads[0]
    note = {"text": "pid=1 session='another' role='hud'"}
    monkeypatch.setattr(GuiAutoImport, "read_lock_owner", lambda *_a: note["text"])
    tab.hudButton.setChecked(True)
    tab._check_hud_process()
    tab.importer.setCallHud.assert_called_once_with(False)
    monkeypatch.setattr(GuiAutoImport, "HUD_READY_WARNING_SECONDS", -1)
    tab._check_hud_process()
    tab._check_hud_process()
    tab.importer.setCallHud.assert_called_once_with(False)
    assert tab.textview.toPlainText().count("gets no hands yet") == 1
    assert "gets no hands yet" in tab.hud_screen.problem_label.text()

    note["text"] = f"pid=2 session={GuiAutoImport.session_id()!r} role='hud'"
    tab._check_hud_process()
    tab.importer.setCallHud.assert_called_with(True)


@pytest.mark.skipif(sys.platform == "win32", reason="requires POSIX flock")
def test_maintenance_waits_for_any_hud_and_holds_new_ones_off(desktop, tmp_path, monkeypatch):
    window, _options, _launch = desktop
    interlocks = window.obtain_global_lock.__func__.__globals__["interlocks"]
    monkeypatch.setattr(interlocks, "LOCK_FILE_DIRECTORY", str(tmp_path))
    monkeypatch.setattr(interlocks, "owner_file_path", lambda name: str(tmp_path / f"{name}.owner"))
    window.lock = MagicMock()
    window._hud_lock = None
    window.warning_box = MagicMock()
    window.tab_auto_import(None)
    tab = window.threads[0]

    # This window's HUD, even before it has taken its lock.
    tab.hudButton.setChecked(True)
    window.settings["global_lock"].acquire.assert_not_called()
    assert window.obtain_global_lock("maintenance") is False
    window.lock.release.assert_called_once()
    window._warn_maintenance_unavailable()
    assert "Turn off the HUD" in window.warning_box.call_args.args[0]
    tab.pipe_to_hud.poll.return_value = 0
    tab._check_hud_process()

    # The HUD of another fpdb.
    other = interlocks.acquire_hud_instance_lock("another HUD")
    assert window.obtain_global_lock("maintenance") is False
    other.release()

    assert window.obtain_global_lock("maintenance")
    with pytest.raises(interlocks.SingleInstanceError):
        interlocks.acquire_hud_instance_lock("a HUD started meanwhile")
    window.release_global_lock()
    interlocks.acquire_hud_instance_lock("a HUD started after").release()

    window.lock.release.reset_mock()
    monkeypatch.setattr(interlocks, "acquire_hud_instance_lock", MagicMock(side_effect=PermissionError("no access")))
    assert window.obtain_global_lock("maintenance") is False
    window.lock.release.assert_called_once()
    window._warn_maintenance_unavailable()
    assert "no access" in window.warning_box.call_args.args[0]

    window.lock.release.reset_mock()
    window._hud_lock = MagicMock()
    window._hud_lock.release.side_effect = OSError
    with pytest.raises(OSError):
        window.release_global_lock()
    window.lock.release.assert_called_once()

    window.lock.acquire.return_value = False
    assert not window.obtain_global_lock("maintenance")
    window._warn_maintenance_unavailable()
    assert "other windows" in window.warning_box.call_args.args[0]


def test_a_hud_that_ignores_the_request_to_quit_is_ended(desktop, monkeypatch):
    window, _options, _launch = desktop
    window.tab_auto_import(None)
    tab = window.threads[0]
    tab.hudButton.setChecked(True)
    process = tab.pipe_to_hud
    process.wait.side_effect = GuiAutoImport.subprocess.TimeoutExpired("HUD_main", 2)
    tab.hudButton.setChecked(False)
    tab._check_hud_process()
    process.terminate.assert_not_called()

    monkeypatch.setattr(GuiAutoImport, "HUD_QUIT_WAIT_SECONDS", -1)
    tab._check_hud_process()
    process.kill.assert_called_once()
    assert process.wait.call_count == 2
    assert tab.pipe_to_hud is process, "still tracked: it has not gone"
    assert not tab.hudButton.isEnabled()

    process.poll.return_value = -9
    tab._check_hud_process()
    assert tab.pipe_to_hud is None
    assert tab.hudButton.isEnabled()


@pytest.mark.parametrize("leave", ["close the tab", "quit"])
def test_the_hud_goes_with_the_tab_and_with_fpdb(desktop, leave):
    window, _options, _launch = desktop
    window.db = None
    window.quitting = False
    window.tab_auto_import(None)
    tab = window.threads[0]
    tab.hudButton.setChecked(True)
    process = tab.pipe_to_hud
    if leave == "quit":
        window.cleanup()
    else:
        tab.shutdown_workers()
    process.stdin.write.assert_called_once_with("quit\n")
    process.terminate.assert_not_called()  # it was given the time to finish
    assert tab.pipe_to_hud is None


def test_the_hud_hears_a_request_to_quit_and_nothing_else():
    from fpdb_3_legacy.hud_quit import QUIT_REQUEST, quit_requested

    reader, writer = os.pipe()
    try:
        assert not quit_requested(reader)
        os.write(writer, QUIT_REQUEST.encode())
        assert quit_requested(reader)
        assert not quit_requested(reader)
    finally:
        os.close(writer)
        os.close(reader)
    with open(os.devnull) as no_pipe:
        assert not quit_requested(no_pipe.fileno())


def test_hands_queued_for_a_hud_that_is_gone_are_dropped():
    importer = SimpleNamespace(callHud=True, close_hud_sender=MagicMock())
    lock = threading.Lock()
    GuiAutoImport.discard_hud_queue(importer, lock)
    importer.close_hud_sender.assert_not_called()

    importer.callHud = False
    with lock:  # an import is sending: it drops them itself when it is done
        GuiAutoImport.discard_hud_queue(importer, lock)
        importer.close_hud_sender.assert_not_called()
    importer.database = MagicMock()
    importer.database.ensure_connection.return_value = False
    GuiAutoImport.AutoImportThread(importer, lock).run()
    importer.close_hud_sender.assert_called_once()
    assert not lock.locked()


def test_the_import_interval_follows_the_hud(desktop):
    window, _options, launch = desktop
    window.tab_auto_import(None)
    tab = window.threads[0]
    tab.startButton.setChecked(True)
    timer = tab.importtimer
    assert (timer.isActive(), timer.interval()) == (True, 60_000)

    tab.hudButton.setChecked(True)
    assert timer.interval() == 5_000
    tab.hudIntervalEntry.setValue(3)
    tab.noHudIntervalEntry.setValue(120)
    assert timer.interval() == 3_000, "a change applies at once, and only the one in use"

    tab.hudButton.setChecked(False)
    assert timer.interval() == 120_000
    tab.pipe_to_hud.poll.return_value = 0
    tab._check_hud_process()

    launch.side_effect = OSError("HUD unavailable")
    tab.hudButton.setChecked(True)
    assert timer.interval() == 120_000
    assert tab.importtimer is timer
    assert timer.isActive()


@pytest.mark.parametrize("leave", [None, "close the tab", "quit"])
def test_changed_intervals_are_saved_once(desktop, qtbot, monkeypatch, leave):
    window, _options, _launch = desktop
    window.db = None
    window.quitting = False
    monkeypatch.setattr(GuiAutoImport, "INTERVAL_SAVE_DELAY_MS", 50 if leave is None else 60_000)
    window.tab_auto_import(None)
    tab = window.threads[0]
    save = window.config.set_auto_import_intervals
    tab.hudIntervalEntry.setValue(4)
    tab.noHudIntervalEntry.setValue(30)
    save.assert_not_called()
    if leave is None:
        qtbot.waitUntil(lambda: save.called)
    elif leave == "quit":
        window.cleanup()
    else:
        tab.shutdown_workers()
    save.assert_called_once_with(with_hud=4, without_hud=30)


def test_a_failed_interval_save_is_tried_again_on_close(desktop):
    window, _options, _launch = desktop
    window.tab_auto_import(None)
    tab = window.threads[0]
    save = window.config.set_auto_import_intervals
    working = save.side_effect
    save.side_effect = OSError("disk full")
    tab.hudIntervalEntry.setValue(4)
    tab._save_intervals()
    window.config.get_auto_import_intervals.return_value = (9, 9)
    tab.follow_intervals(window.config)
    assert (tab.hudIntervalEntry.value(), tab.noHudIntervalEntry.value()) == (4, 9), "what is not saved yet stays"

    save.side_effect = working
    tab.shutdown_workers()
    assert save.call_count == 2
    tab._save_pending_intervals()
    assert save.call_count == 2


def test_only_the_changed_interval_is_saved_and_the_other_is_followed(desktop):
    window, _options, _launch = desktop
    window.tab_auto_import(None)
    tab = window.threads[0]
    save = window.config.set_auto_import_intervals
    save.side_effect = lambda with_hud: (with_hud, 120)  # changed by another fpdb
    tab.startButton.setChecked(True)
    tab.hudIntervalEntry.setValue(4)
    tab._save_intervals()
    save.assert_called_once_with(with_hud=4)
    assert tab.noHudIntervalEntry.value() == 120
    assert tab.importtimer.interval() == 120_000


def test_closing_the_tab_cancels_an_injection_before_saving(desktop, monkeypatch):
    window, _options, _launch = desktop
    window.tab_auto_import(None)
    tab = window.threads[0]
    order = []
    monkeypatch.setattr(tab, "_cancel_swc_attach", lambda: order.append("cancel"))
    monkeypatch.setattr(tab, "stop_hud", lambda: order.append("HUD"))
    window.config.set_auto_import_intervals.side_effect = lambda **_k: order.append("save") or (4, 60)
    tab.hudIntervalEntry.setValue(4)
    tab.shutdown_workers()
    assert order == ["cancel", "HUD", "save"]


def test_loading_the_profile_keeps_the_intervals_in_step(desktop, monkeypatch):
    window, options, _launch = desktop
    options.config = options.dbname = None
    window.tab_auto_import(None)
    tab = window.threads[0]
    old = window.config
    tab.hudIntervalEntry.setValue(4)
    new = MagicMock(file_error=None, example_copy=False, wrongConfigVersion=False, config_reference_errors=[])
    new.get_auto_import_intervals.return_value = (4, 90)
    new.get_db_parameters.return_value = {"db-server": "sqlite"}
    load = MagicMock(side_effect=lambda **_k: old.set_auto_import_intervals.assert_called_once_with(with_hud=4) or new)
    monkeypatch.setattr(GuiAutoImport.Configuration, "Config", load)
    window._configured_log_dir = new.dir_log
    window.lock = MagicMock()
    window.db = MagicMock(wrongDbVersion=False)
    monkeypatch.setattr(window, "validate_config", MagicMock())
    window.load_profile()
    assert window.config is new
    assert tab.config is old, "the one its importer reads hands with"
    old.adopt_auto_import_intervals.assert_called_with(4, 90)
    assert tab.noHudIntervalEntry.value() == 90

    tab.noHudIntervalEntry.setValue(30)
    old.set_auto_import_intervals.side_effect = lambda without_hud: (4, without_hud)
    tab._save_intervals()
    new.adopt_auto_import_intervals.assert_called_once_with(4, 30)


@pytest.mark.parametrize("message", ["1 changes applied successfully", "No changes detected"])
def test_a_reloaded_interval_is_used_at_once(desktop, monkeypatch, message):
    window, _options, _launch = desktop
    window.tab_auto_import(None)
    tab = window.threads[0]
    tab.startButton.setChecked(True)
    reloaded = MagicMock()
    reloaded.get_auto_import_intervals.return_value = (7, 70)
    manager = MagicMock(initialized=True)
    manager.reload_config.return_value = (True, message, [])
    manager.get_config.return_value = reloaded
    monkeypatch.setitem(window.reload_config.__func__.__globals__, "ConfigurationManager", lambda: manager)
    window.info_box = MagicMock()
    window.reload_config()
    assert (tab.hudIntervalEntry.value(), tab.noHudIntervalEntry.value()) == (7, 70)
    assert tab.importtimer.interval() == 70_000
    assert not tab._unsaved_intervals


def _shown(window) -> str:
    return window.nb_tab_names[window.nb.currentIndex()]


def test_the_hud_has_a_screen_of_its_own(desktop):
    window, _options, launch = desktop
    window.tab_hud(None)
    tab = window.threads[0]
    assert window.nb_tab_names == ["HUD"]
    assert window.nb.currentWidget() is tab.hud_screen
    assert tab.hud_screen.isAncestorOf(tab.hudButton)
    tab.hudButton.setChecked(True)
    launch.assert_called_once()

    window.tab_auto_import(None)
    assert window.nb.currentWidget() is tab, "both screens share one importer"
    assert not tab.isAncestorOf(tab.hudButton)
    window.tab_hud(None)
    assert (window.nb_tab_names, _shown(window)) == (["HUD", "Auto Import"], "HUD")


def test_closing_one_screen_leaves_the_other_running(desktop):
    window, _options, _launch = desktop
    window.tab_auto_import(None)
    window.tab_hud(None)
    tab = window.threads[0]
    tab.startButton.setChecked(True)
    tab.hudButton.setChecked(True)
    process = tab.pipe_to_hud

    window.close_tab(window.nb_tab_names.index("HUD"))
    process.stdin.write.assert_called_once_with("quit\n")
    process.poll.return_value = 0
    tab._check_hud_process()
    assert tab.doAutoImportBool

    window.tab_hud(None)
    tab.hudButton.setChecked(True)
    window.close_tab(window.nb_tab_names.index("Auto Import"))
    assert not tab.doAutoImportBool
    assert tab.hud_is_running()
    assert tab in window.threads, "still found when fpdb quits or the database is maintained"

    process = tab.pipe_to_hud
    window.close_tab(0)
    process.wait.assert_called_once()
    assert (window.threads, window.nb_tab_names) == ([], [])
    tab.importer.close.assert_called_once()


def test_closing_auto_import_keeps_a_hud_whose_screen_is_not_open(desktop):
    window, options, _launch = desktop
    options.autoimport = True
    window.tab_auto_import(None)
    tab = window.threads[0]
    window.close_tab(0)
    assert tab.hud_is_running()
    assert not tab.doAutoImportBool
    window.tab_hud(None)
    assert window.nb.currentWidget() is tab.hud_screen


@pytest.mark.parametrize("asked", [True, False], ids=["asked to quit", "closed on its own"])
def test_the_importer_goes_once_its_screens_and_the_hud_are_gone(desktop, asked):
    window, _options, _launch = desktop
    window.tab_auto_import(None)
    window.tab_hud(None)
    tab = window.threads[0]
    tab.hudButton.setChecked(True)
    if asked:
        window.close_tab(window.nb_tab_names.index("HUD"))
        window.close_tab(0)
    else:
        # Both screens gone with the HUD running: as when --autoimport started it.
        window.nb.removeTab(window.nb_tab_names.index("HUD"))
        window.nb_tab_names.remove("HUD")
        window.threads.remove(tab.hud_screen)
        window.close_tab(0)
    assert window.threads == [tab]
    tab.importer.close.assert_not_called()

    tab.pipe_to_hud.poll.return_value = 0
    tab._check_hud_process()
    QApplication.processEvents()
    assert window.threads == []
    tab.importer.close.assert_called_once()


def test_closing_both_screens_during_a_slow_import_gives_the_lock_back(desktop, monkeypatch):
    window, _options, _launch = desktop
    window.tab_auto_import(None)
    window.tab_hud(None)
    tab = window.threads[0]
    lock = window.settings["global_lock"]
    tab.startButton.setChecked(True)
    tab.import_thread = MagicMock()
    tab.import_thread.isRunning.return_value = True
    tab.import_thread.wait.return_value = False
    capture = MagicMock()
    capture.isRunning.return_value = True  # outlasts its wait too
    tab.swc_tailing_thread = capture
    adopted = []
    monkeypatch.setattr(GuiAutoImport.Importer, "adopt_orphaned_import", lambda *args: adopted.append(args))

    window.close_tab(window.nb_tab_names.index("Auto Import"))
    assert tab._stop_cleanup_pending
    window.close_tab(0)
    lock.release.assert_not_called()
    [(kept, _nothing), (thread, cleanup)] = adopted
    assert kept is capture
    capture.stop.assert_called_once()
    capture.setParent.assert_called_once_with(None)
    assert thread is tab.import_thread
    tab.import_thread.isRunning.return_value = False
    tab._wait_for_import_worker_stop()
    lock.release.assert_not_called()
    cleanup()
    lock.release.assert_called_once()


def test_the_hud_screen_says_why_the_hud_did_not_start(desktop):
    window, _options, launch = desktop
    working = launch.side_effect
    launch.side_effect = OSError("HUD unavailable")
    window.tab_hud(None)
    tab = window.threads[0]
    problem = tab.hud_screen.problem_label
    tab.hudButton.setChecked(True)
    assert problem.text() == "OSError: HUD unavailable"
    assert not problem.isHidden()

    launch.side_effect = working
    tab.hudButton.setChecked(True)
    assert problem.isHidden()


def test_the_hud_screen_opens_the_hud_settings(desktop, monkeypatch):
    from PySide6.QtWidgets import QPushButton

    from fpdb_3_legacy.hud_screen import HUD_SETTINGS

    window, _options, _launch = desktop
    opened = []
    for _label, handler in HUD_SETTINGS:
        monkeypatch.setattr(window, handler, lambda _widget, name=handler: opened.append(name))
    window.tab_hud(None)
    for button in window.threads[0].hud_screen.findChildren(QPushButton):
        button.click()
    assert opened == [handler for _label, handler in HUD_SETTINGS]


def test_stopping_a_slow_hud_clears_its_warning(desktop, monkeypatch):
    window, _options, _launch = desktop
    window.tab_hud(None)
    tab = window.threads[0]
    monkeypatch.setattr(GuiAutoImport, "read_lock_owner", lambda *_a: None)
    monkeypatch.setattr(GuiAutoImport, "HUD_READY_WARNING_SECONDS", -1)
    tab.hudButton.setChecked(True)
    tab._check_hud_process()
    assert not tab.hud_screen.problem_label.isHidden()
    tab.hudButton.setChecked(False)
    assert tab.hud_screen.problem_label.isHidden()


def test_recreated_tables_get_the_histories_again(desktop, monkeypatch):
    window, _options, _launch = desktop
    window.tab_auto_import(None)
    window.tab_hud(None)
    tab = window.threads[0]
    window.close_tab(window.nb_tab_names.index("Auto Import"))
    names = window.dia_recreate_tables.__func__.__globals__
    box = MagicMock()
    box.return_value.exec.return_value = box.Yes
    monkeypatch.setitem(names, "QMessageBox", box)
    window.obtain_global_lock = MagicMock(return_value=True)
    window.release_global_lock = MagicMock()
    window.db = MagicMock()
    window.dia_recreate_tables(None)
    window.db.recreate_tables.assert_called_once()
    tab.importer.clearFileList.assert_called_once()


def test_refreshing_the_settings_stays_on_the_database_in_use(desktop):
    window, _options, _launch = desktop
    window.config = MagicMock(db_selected="chosen", supported_databases={"chosen": 1, "default": 2})
    window.config.reload.side_effect = lambda: setattr(window.config, "db_selected", "default") or True
    assert window._refresh_config("chosen")
    assert window.config.db_selected == "chosen"
    window.config.reload.side_effect = lambda: False
    assert not window._refresh_config("chosen")


@pytest.mark.parametrize("started", [True, False])
def test_auto_import_waits_for_the_import_asked_for_in_the_setup(desktop, monkeypatch, started):
    window, options, _launch = desktop
    tab = MagicMock(spec=["import_configured_folders", "import_ended"])
    tab.import_configured_folders.return_value = started
    names = type(window).import_configured_folders.__globals__
    monkeypatch.setattr(names["GuiBulkImport"], "GuiBulkImport", MagicMock)
    window.nb = MagicMock()
    window.nb.currentWidget.return_value = tab
    monkeypatch.setattr(window, "tab_bulk_import", MagicMock())
    start = MagicMock()
    monkeypatch.setattr(window, "tab_auto_import", start)
    window.import_configured_folders(then_auto_import=True)
    if started:
        start.assert_not_called()
        tab.import_ended.connect.call_args.args[0]()
    start.assert_called_once()
    assert options.autoimport
