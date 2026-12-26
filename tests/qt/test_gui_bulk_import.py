from __future__ import annotations

import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtWidgets import QWidget


class FakeLock:
    def __init__(self):
        self.acquired = False
        self.released = False

    def acquire(self, wait=False, source=None):
        self.acquired = True
        return True

    def release(self):
        self.released = True


class FakeCursor:
    def execute(self, sql):
        self.sql = sql

    def fetchone(self):
        return (7,)

    def close(self):
        self.closed = True


class FakeDatabase:
    def __init__(self):
        self.cursor = FakeCursor()
        self.rolled_back = False

    def rollback(self):
        self.rolled_back = True


class FakeImporter:
    result = (3, 1, 0, 0, 0, 0.1)
    error: Exception | None = None
    delay = 0

    def __init__(self, *args, **kwargs):
        self.database = FakeDatabase()
        self.files = []
        self.filelist = {}
        self.run_called = False
        self.cleared = 0
        self.mode = None
        self.call_hud = None
        self.hands_in_db = None
        self.progress_callbacks = None
        self.move_imported = None
        self.move_failed = None

    def phh_summary(self):
        # No PHH file in these imports (#381).
        return None

    def clearFileList(self):
        self.cleared += 1
        self.filelist = {}

    def addBulkImportImportFileOrDir(self, path, site="auto"):
        self.files.append((path, site))
        self.filelist[path] = (path, site)

    def set_progress_callbacks(self, start_cb, update_cb, end_cb):
        self.progress_callbacks = (start_cb, update_cb, end_cb)

    def runImport(self):
        self.run_called = True
        if self.delay:
            time.sleep(self.delay)
        if self.error:
            raise self.error
        return self.result

    def setHandsInDB(self, value):
        self.hands_in_db = value

    def setMode(self, value):
        self.mode = value

    def setThreads(self, value):
        self.threads = value

    def setCallHud(self, value):
        self.call_hud = value

    def setMoveImportedFiles(self, enabled, target_dir=None):
        self.move_imported = (enabled, target_dir)

    def setMoveFailedFiles(self, enabled, target_dir=None):
        self.move_failed = (enabled, target_dir)


class FakeConfig:
    supported_sites = {}


class RefreshParent(QWidget):
    def __init__(self):
        super().__init__()
        self.refreshed = False
        self.data_changed = False

    def refresh_after_import(self, *, data_changed=True):
        self.refreshed = True
        self.data_changed = data_changed


@pytest.fixture
def bulk_import_widget(qtbot, monkeypatch):
    from fpdb_3_legacy import GuiBulkImport

    FakeImporter.result = (3, 1, 0, 0, 0, 0.1)
    FakeImporter.error = None
    FakeImporter.delay = 0
    monkeypatch.setattr(GuiBulkImport.Importer, "Importer", FakeImporter)
    monkeypatch.setattr(GuiBulkImport.QMessageBox, "information", lambda *a, **k: None)

    lock = FakeLock()
    widget = GuiBulkImport.GuiBulkImport({"global_lock": lock}, FakeConfig(), sql=None)
    qtbot.addWidget(widget)
    widget.show()
    return widget, lock


@pytest.mark.qt
def test_import_button_triggers_use_case(qtbot, bulk_import_widget, tmp_path):
    widget, lock = bulk_import_widget
    widget.importDir.setText(str(tmp_path))

    widget.load_clicked()
    qtbot.waitUntil(lambda: widget.load_button.isEnabled(), timeout=10_000)

    assert lock.acquired is True
    assert lock.released is True
    assert widget.importer.run_called is True
    assert widget.importer.files == [(str(tmp_path), "auto")]
    assert widget.importer.progress_callbacks is not None
    assert widget.importer.hands_in_db == 7
    assert widget.importer.mode == "bulk"
    assert widget.importer.threads == -1  # equity workers, as the command line uses (#443)
    assert widget.importer.call_hud is False


@pytest.mark.qt
def test_configured_import_uses_selected_site(qtbot, monkeypatch, tmp_path):
    from fpdb_3_legacy import GuiBulkImport

    class FakeSite:
        enabled = True
        HH_path = str(tmp_path)
        TS_path = ""

    class ConfigWithSite:
        supported_sites = {"Unibet": FakeSite()}

    FakeImporter.result = (1, 0, 0, 0, 0, 0.1)
    FakeImporter.error = None
    FakeImporter.delay = 0
    monkeypatch.setattr(GuiBulkImport.Importer, "Importer", FakeImporter)
    monkeypatch.setattr(GuiBulkImport.QMessageBox, "information", lambda *a, **k: None)

    lock = FakeLock()
    widget = GuiBulkImport.GuiBulkImport({"global_lock": lock}, ConfigWithSite(), sql=None)
    qtbot.addWidget(widget)
    widget.show()
    widget.import_tree.topLevelItem(0).setCheckState(0, Qt.CheckState.Checked)

    widget.load_clicked()
    qtbot.waitUntil(lambda: widget.load_button.isEnabled(), timeout=10_000)

    assert widget.importer.files == [(str(tmp_path), "Unibet")]


@pytest.mark.qt
def test_progress_bar_tracks_running_import(qtbot, bulk_import_widget, tmp_path):
    widget, _lock = bulk_import_widget
    FakeImporter.delay = 0.2
    widget.importDir.setText(str(tmp_path))

    widget.load_clicked()
    qtbot.waitUntil(lambda: widget.progress_bar.isVisible(), timeout=1_000)

    assert widget.load_button.isEnabled() is False
    assert widget.load_button.text() == "Importing..."
    assert widget.progress_bar.minimum() == 0
    assert widget.progress_bar.maximum() == 0

    qtbot.waitUntil(lambda: widget.load_button.isEnabled(), timeout=10_000)

    assert widget.load_button.text() == "Bulk Import"
    assert widget.progress_bar.isVisible() is False


@pytest.mark.qt
def test_error_dialog_releases_ui_and_lock(qtbot, bulk_import_widget, monkeypatch, tmp_path):
    from fpdb_3_legacy import GuiBulkImport

    widget, lock = bulk_import_widget
    captured_warning = {}
    FakeImporter.error = RuntimeError("partial hand")
    widget.importDir.setText(str(tmp_path))

    def capture_warning(parent, title, message):
        captured_warning["parent"] = parent
        captured_warning["title"] = title
        captured_warning["message"] = message

    monkeypatch.setattr(GuiBulkImport.QMessageBox, "warning", capture_warning)

    widget.load_clicked()
    qtbot.waitUntil(lambda: widget.load_button.isEnabled(), timeout=10_000)

    assert lock.released is True
    assert widget.importer.cleared == 2
    assert widget.progress_bar.isVisible() is False
    assert captured_warning == {
        "parent": widget,
        "title": "Bulk Import Error",
        "message": "partial hand",
    }


@pytest.mark.qt
def test_successful_import_refreshes_parent(qtbot, monkeypatch, tmp_path):
    from fpdb_3_legacy import GuiBulkImport

    FakeImporter.result = (3, 1, 0, 0, 0, 0.1)
    FakeImporter.error = None
    FakeImporter.delay = 0
    monkeypatch.setattr(GuiBulkImport.Importer, "Importer", FakeImporter)
    monkeypatch.setattr(GuiBulkImport.QMessageBox, "information", lambda *a, **k: None)

    lock = FakeLock()
    parent = RefreshParent()
    qtbot.addWidget(parent)
    parent.show()
    widget = GuiBulkImport.GuiBulkImport({"global_lock": lock}, FakeConfig(), sql=None, parent=parent)
    widget.show()
    widget.importDir.setText(str(tmp_path))

    widget.load_clicked()
    qtbot.waitUntil(lambda: widget.load_button.isEnabled(), timeout=10_000)

    assert parent.refreshed is True
    assert parent.data_changed is True


@pytest.mark.qt
def test_ui_event_loop_remains_responsive_during_import(qtbot, bulk_import_widget, tmp_path):
    widget, _lock = bulk_import_widget
    FakeImporter.delay = 0.3
    widget.importDir.setText(str(tmp_path))
    marker = []

    widget.load_clicked()
    QTimer.singleShot(20, lambda: marker.append("tick"))

    qtbot.waitUntil(lambda: bool(marker), timeout=1_000)

    assert widget.load_button.isEnabled() is False
    assert widget.importer.run_called is True

    qtbot.waitUntil(lambda: widget.load_button.isEnabled(), timeout=10_000)


@pytest.mark.qt
def test_no_importable_files_warns_user(qtbot, monkeypatch, tmp_path):
    """When the selected sources hold no importable files, the user is told."""
    from fpdb_3_legacy import GuiBulkImport

    class EmptyImporter(FakeImporter):
        def addBulkImportImportFileOrDir(self, path, site="auto"):
            # Simulate a directory with no importable hand-history files.
            self.files.append((path, site))

    EmptyImporter.result = (0, 0, 0, 0, 0, 0.0)
    EmptyImporter.error = None
    EmptyImporter.delay = 0
    monkeypatch.setattr(GuiBulkImport.Importer, "Importer", EmptyImporter)

    captured = {}

    def capture_warning(parent, title, message):
        captured["title"] = title
        captured["message"] = message

    monkeypatch.setattr(GuiBulkImport.QMessageBox, "warning", capture_warning)
    monkeypatch.setattr(GuiBulkImport.QMessageBox, "information", lambda *a, **k: None)

    lock = FakeLock()
    widget = GuiBulkImport.GuiBulkImport({"global_lock": lock}, FakeConfig(), sql=None)
    qtbot.addWidget(widget)
    widget.show()
    widget.importDir.setText(str(tmp_path))

    widget.load_clicked()
    qtbot.waitUntil(lambda: widget.load_button.isEnabled(), timeout=10_000)

    assert captured["title"] == "Bulk Import"
    assert "No importable" in captured["message"]
    assert lock.released is True


@pytest.mark.qt
def test_a_phh_import_reports_its_own_counts(qtbot, monkeypatch, tmp_path):
    """PHH files (#381): the completion message adds found / unsupported / malformed."""
    from fpdb_3_legacy import GuiBulkImport
    from fpdb_3_legacy.phh_import import PHHImportResult

    class PHHImporter(FakeImporter):
        def phh_summary(self):
            return PHHImportResult(discovered=5, imported=2, duplicates=1, unsupported=1, malformed=1, seconds=0.2)

    PHHImporter.result = (2, 1, 0, 1, 1, 0.2)
    PHHImporter.error = None
    PHHImporter.delay = 0
    monkeypatch.setattr(GuiBulkImport.Importer, "Importer", PHHImporter)
    captured = {}
    monkeypatch.setattr(
        GuiBulkImport.QMessageBox, "information", lambda parent, title, message: captured.update(message=message)
    )

    widget = GuiBulkImport.GuiBulkImport({"global_lock": FakeLock()}, FakeConfig(), sql=None)
    qtbot.addWidget(widget)
    widget.show()
    widget.importDir.setText(str(tmp_path))
    widget.load_clicked()
    qtbot.waitUntil(lambda: "message" in captured, timeout=10_000)

    assert "Skipped: 1" in captured["message"]
    for line in ("PHH hands found: 5", "Unsupported variants: 1", "Malformed: 1"):
        assert line in captured["message"]


def _widget_with_sites(qtbot, monkeypatch, tmp_path, settings=None):
    """A Bulk Import tab listing one configured cash and one tourney directory."""
    from fpdb_3_legacy import GuiBulkImport

    class FakeSite:
        enabled = True
        HH_path = str(tmp_path / "cash")
        TS_path = str(tmp_path / "tourney")

    class ConfigWithSite:
        supported_sites = {"Bwin.fr Poker": FakeSite()}

    FakeImporter.result = (1, 0, 0, 0, 0, 0.1)
    FakeImporter.error = None
    FakeImporter.delay = 0
    monkeypatch.setattr(GuiBulkImport.Importer, "Importer", FakeImporter)
    monkeypatch.setattr(GuiBulkImport.QMessageBox, "information", lambda *a, **k: None)

    widget = GuiBulkImport.GuiBulkImport({"global_lock": FakeLock(), **(settings or {})}, ConfigWithSite(), sql=None)
    qtbot.addWidget(widget)
    widget.show()
    return widget


def _click_row(qtbot, widget, row, column):
    tree = widget.import_tree
    rect = tree.visualItemRect(tree.topLevelItem(row))
    x = tree.header().sectionViewportPosition(column) + 8
    qtbot.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(x, rect.center().y()))


@pytest.mark.qt
def test_clicking_a_configured_row_picks_it_for_import(qtbot, monkeypatch, tmp_path):
    """#662: a click on the row, not only on its (barely visible) box, picks it."""
    widget = _widget_with_sites(qtbot, monkeypatch, tmp_path)
    tourney = widget.import_tree.topLevelItem(1)

    _click_row(qtbot, widget, 1, column=1)
    assert tourney.checkState(0) == Qt.CheckState.Checked

    widget.load_clicked()
    qtbot.waitUntil(lambda: widget.load_button.isEnabled(), timeout=10_000)

    assert widget.importer.files == [(str(tmp_path / "tourney"), "Bwin.fr Poker")]


@pytest.mark.qt
def test_clicking_a_picked_row_again_unpicks_it(qtbot, monkeypatch, tmp_path):
    widget = _widget_with_sites(qtbot, monkeypatch, tmp_path)
    cash = widget.import_tree.topLevelItem(0)

    _click_row(qtbot, widget, 0, column=1)
    _click_row(qtbot, widget, 0, column=1)

    assert cash.checkState(0) == Qt.CheckState.Unchecked
    assert cash.isSelected() is False


@pytest.mark.qt
def test_clicking_the_check_box_toggles_it_once(qtbot, monkeypatch, tmp_path):
    """The box shows the selection; a click on it must not toggle it a second time."""
    widget = _widget_with_sites(qtbot, monkeypatch, tmp_path)
    cash = widget.import_tree.topLevelItem(0)

    _click_row(qtbot, widget, 0, column=0)

    assert cash.isSelected() is True
    assert cash.checkState(0) == Qt.CheckState.Checked


@pytest.mark.qt
def test_missing_default_path_is_not_imported_as_a_folder(qtbot, monkeypatch, tmp_path):
    """#662: the 'default path does not exist' message stays out of the folder field and the import."""
    from fpdb_3_legacy import Configuration, GuiBulkImport

    told = {}
    widget = _widget_with_sites(
        qtbot, monkeypatch, tmp_path, settings={"bulkImport-defaultPath": Configuration.MISSING_DEFAULT_PATH}
    )
    monkeypatch.setattr(
        GuiBulkImport.QMessageBox, "information", lambda parent, title, message: told.update(message=message)
    )

    assert widget.importDir.text() == ""

    widget.load_clicked()

    assert widget.importer.run_called is False
    assert widget.settings["global_lock"].released is True
    assert "Select at least one configured directory" in told["message"]


@pytest.mark.qt
def test_a_folder_macos_refuses_to_list_asks_for_access(qtbot, monkeypatch, tmp_path):
    """#662: a protected folder (Bwin.fr's Tables) is not reported as empty."""
    from fpdb_3_legacy import GuiBulkImport

    warnings = []
    widget = _widget_with_sites(qtbot, monkeypatch, tmp_path)
    monkeypatch.setattr(GuiBulkImport, "_cannot_list", lambda path: path == str(tmp_path / "cash"))
    monkeypatch.setattr(
        GuiBulkImport.QMessageBox, "warning", lambda parent, title, message: warnings.append((title, message))
    )

    class EmptyImporter(FakeImporter):
        def addBulkImportImportFileOrDir(self, path, site="auto"):
            self.files.append((path, site))

    widget.importer = EmptyImporter()
    widget.import_tree.topLevelItem(0).setSelected(True)
    widget.load_clicked()
    qtbot.waitUntil(lambda: widget.load_button.isEnabled(), timeout=10_000)

    assert [title for title, _ in warnings] == ["Folder access needed"]
    assert str(tmp_path / "cash") in warnings[0][1]


def test_cannot_list_tells_a_refused_folder_from_an_empty_one(tmp_path, monkeypatch):
    from fpdb_3_legacy import GuiBulkImport

    assert GuiBulkImport._cannot_list(str(tmp_path)) is False
    assert GuiBulkImport._cannot_list(str(tmp_path / "missing")) is False

    def refuse(path):
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(GuiBulkImport.os, "listdir", refuse)
    assert GuiBulkImport._cannot_list(str(tmp_path)) is True


@pytest.mark.qt
def test_partial_import_moved_to_imported_directory_remains_debuggable(bulk_import_widget, tmp_path):
    widget, _lock = bulk_import_widget
    imported_dir = tmp_path / "imported"
    imported_dir.mkdir()
    moved_history = imported_dir / "partial.txt"
    moved_history.write_text("hand history", encoding="utf-8")

    widget.importer.settings = {
        "moveimportedfiles": True,
        "moveImportedFilesDir": str(imported_dir),
        "movefailedfiles": True,
        "moveFailedFilesDir": str(tmp_path / "failed"),
    }
    widget.importer.file_results = {
        str(tmp_path / "partial.txt"): SimpleNamespace(errors=0, partial=1, skipped=0, is_summary_file=False),
    }

    assert widget._failed_import_paths() == [moved_history]


@pytest.fixture
def review(bulk_import_widget, monkeypatch, tmp_path):
    """The import tab with a failed-hand queue of its own and an import to finish by hand."""
    from fpdb_3_legacy import IdentifySite, failed_hand_debug
    from fpdb_3_legacy.Importer import FileImportResult

    widget, _lock = bulk_import_widget
    queue = failed_hand_debug.FailedHandRegistry(tmp_path / "queue.json")
    monkeypatch.setattr(queue, "_schedule_persist_locked", lambda: None)
    monkeypatch.setattr(failed_hand_debug, "failed_hands", queue)
    monkeypatch.setattr(
        IdentifySite,
        "IdentifySite",
        lambda config: SimpleNamespace(read_file=lambda path: (Path(path).read_text(encoding="utf-8"), "utf-8")),
    )
    monkeypatch.setattr(widget, "_show_summary", lambda text, *, review: None)
    widget.importer.settings = {}
    widget.starttime = time.time()

    def fail_hand(name, text="hand"):
        queue.add(
            site="Site",
            converter="Converter",
            source=str(tmp_path / name),
            mode="bulk",
            hand_index=1,
            failure_type="error",
            message="",
            raw_text=text,
        )

    def finish(**results):
        """End an import whose files, by stem, gave these results; the files exist."""
        widget.importer.file_results = {}
        for stem, counts in results.items():
            path = tmp_path / f"{stem}{counts.pop('suffix', '.txt')}"
            path.write_text(f"file {stem}", encoding="utf-8")
            widget.importer.file_results[str(path)] = FileImportResult("Site", **counts)
        widget.import_finished((len(results), (0, 0, 0, 0, 0, 0.1), []))

    def start():
        widget._queued_before = widget._queued_hands()

    debugger = SimpleNamespace(shown=[], show_failed_hands=lambda: debugger.shown.append("queue"))
    widget.main_window = SimpleNamespace(show_parser_debugger=lambda: debugger, refresh_after_import=lambda **_k: None)
    return SimpleNamespace(
        widget=widget, queue=queue, fail_hand=fail_hand, start=start, finish=finish, debugger=debugger, tmp_path=tmp_path
    )


@pytest.mark.qt
def test_review_errors_is_offered_only_after_an_import_that_left_hands_behind(review):
    button = review.widget.review_button
    assert button.isHidden()

    review.finish(good={"stored": 3})
    assert button.isHidden()

    review.start()
    review.fail_hand("mixed.txt")
    review.finish(mixed={"errors": 2, "partial": 1})
    assert not button.isHidden()
    assert button.text() == "Review errors (3)"

    review.start()
    review.finish(good={"stored": 3})
    assert button.isHidden()


@pytest.mark.qt
def test_review_counts_only_what_the_parser_debugger_can_read(review):
    review.finish(
        summary={"errors": 1, "is_summary_file": True},
        phh={"errors": 1, "suffix": ".phh"},
        filtered={"skipped": 5},
    )
    assert review.widget.review_button.isHidden()

    review.widget.importer.storage_fault = OSError("disk")
    review.finish(damaged={"errors": 1})
    assert review.widget.review_button.isHidden()


@pytest.mark.qt
def test_review_lists_the_hands_and_the_whole_files_of_this_import(review):
    """A hand queued for one file, or by an earlier import, hides no other failure."""
    review.fail_hand("whole.txt", "failed last week")
    review.fail_hand("again.txt", "fails every time")
    review.start()
    review.fail_hand("again.txt", "fails every time")
    review.fail_hand("hand.txt", "failed today")
    review.finish(again={"errors": 1}, hand={"errors": 1}, whole={"errors": 1})
    assert review.widget.review_button.text() == "Review errors (3)"

    review.widget.review_button.click()
    review.widget.review_button.click()

    texts = [(entry.raw_text, entry.attempts) for entry in review.queue.entries()]
    assert texts == [("file whole", 1), ("failed today", 1), ("fails every time", 2), ("failed last week", 1)]
    assert review.debugger.shown == ["queue", "queue"]


@pytest.mark.qt
def test_review_opens_a_file_too_large_for_the_queue(review, monkeypatch):
    from fpdb_3_legacy import failed_hand_debug

    monkeypatch.setattr(failed_hand_debug, "MAX_ENTRY_BYTES", 3)
    review.finish(huge={"errors": 1})
    shown = review.debugger.shown
    review.debugger.clear_debugger = lambda: shown.append("cleared")
    review.debugger.site_combo = SimpleNamespace(setCurrentIndex=lambda index: shown.append(index))
    review.debugger.load_file = shown.append

    review.widget.review_button.click()

    assert shown == ["cleared", 0, review.tmp_path / "huge.txt", "queue"]


@pytest.mark.qt
@pytest.mark.parametrize(("pressed", "reviews"), [("Review errors", 1), ("Close", 0)])
def test_completion_message_leads_to_the_review(bulk_import_widget, monkeypatch, pressed, reviews):
    from fpdb_3_legacy import GuiBulkImport

    widget, _lock = bulk_import_widget
    calls = []
    monkeypatch.setattr(widget, "review_errors", lambda: calls.append(True))

    def press(box):
        next(button for button in box.buttons() if button.text().replace("&", "") == pressed).click()

    monkeypatch.setattr(GuiBulkImport.QMessageBox, "exec", press)
    widget._show_summary("Errors: 1", review=True)
    assert len(calls) == reviews
