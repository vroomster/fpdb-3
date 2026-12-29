"""Saving the preferences with screens open: which are reopened, and which are left alone."""

# pylint: disable=protected-access  # the main window's own steps

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest
from PySide6.QtWidgets import QTabWidget, QWidget

from fpdb_3_legacy import nav_sidebar
from tests.test_tab_open_reporting import _load_fpdb_method

pytestmark = pytest.mark.qt


class _Window:
    """The main window's tabs and what a reload needs of the rest."""

    def __init__(self, names: list[str]) -> None:
        self.nb = QTabWidget()
        self.nb_tab_names = list(names)
        self.threads: list[Any] = []
        self.config = SimpleNamespace(file="old")
        self.closed: list[str] = []
        self.opened: list[str] = []
        self.warnings: list[str] = []
        self.info_box = MagicMock()
        for name in names:
            self.nb.addTab(QWidget(), name)
        self.nb.setCurrentIndex(len(names) - 1)

    def close_tab(self, index: int) -> None:
        self.closed.append(self.nb_tab_names.pop(index))
        self.nb.removeTab(index)

    def _show_screen(self, entry: nav_sidebar.NavEntry) -> None:
        assert self.config.file == "new", "opened on the settings just read"
        self.opened.append(entry.tab)

    def warning_box(self, text: str) -> None:
        self.warnings.append(text)


def _reload(names: list[str], qtbot, show: int | None = None, *, unchanged: bool = False) -> _Window:
    window = _Window(names)
    qtbot.addWidget(window.nb)
    if show is not None:
        window.nb.setCurrentIndex(show)
    manager = MagicMock(initialized=True)
    manager.reload_config.return_value = (True, "changed", [])
    manager.get_config.return_value = SimpleNamespace(file="new")
    stays = _load_fpdb_method("_stays_open_on_reload")
    names_used = {
        "ConfigurationManager": lambda: manager,
        "entry_for_tab": nav_sidebar.entry_for_tab,
        "report_for_tab": nav_sidebar.report_for_tab,
        "_": lambda text: text,
    }
    stays.__globals__.update(names_used)
    window._stays_open_on_reload = stays  # type: ignore[attr-defined]
    reload_config = _load_fpdb_method("reload_config")
    reload_config.__globals__.update(names_used)
    reload_config(window, unchanged=unchanged)
    return window


def test_a_running_import_is_left_alone(qtbot) -> None:
    window = _reload(["HUD"], qtbot)
    assert (window.closed, window.opened, window.config.file) == ([], [], "new")

    window = _reload(["HUD", "Auto Import", "Bulk Import", "Graphs"], qtbot)
    assert (window.closed, window.opened, window.config.file) == (["Graphs"], ["Graphs"], "new")


def test_the_open_reports_are_closed_and_the_one_on_show_comes_back(qtbot) -> None:
    window = _reload(["Ring Player Stats", "Graphs", "Hand Viewer"], qtbot, show=1)
    assert window.closed == ["Ring Player Stats", "Hand Viewer", "Graphs"]  # the one on show last
    assert window.opened == ["Graphs"]
    assert not window.warnings


def test_the_first_start_has_no_screen_yet(qtbot) -> None:
    window = _reload([], qtbot)
    assert window.config.file == "new"
    assert not window.warnings


@pytest.mark.parametrize("name", ["Research Browser", "Study Explorer", "Hand Viewer (2)", "Session hands"])
def test_a_screen_with_work_of_its_own_is_not_closed(qtbot, name) -> None:
    window = _reload(["Graphs", name], qtbot)
    assert window.closed == []
    assert window.config.file == "old"
    assert "Close Screen" in window.warnings[0]


def test_the_menu_closes_the_screen_on_show(qtbot) -> None:
    from fpdb_3_legacy.menu_layout import menu_layout

    items = [item for menu in menu_layout() for item in menu.items if item.handler == "close_current_screen"]
    assert [item.shortcut for item in items] == ["Ctrl+W"]
    window = _Window(["Graphs", "Hand Viewer"])
    qtbot.addWidget(window.nb)
    close = _load_fpdb_method("close_current_screen")
    for _press in range(3):  # once more than there are screens
        close(window, None, None)
    assert window.closed == ["Hand Viewer", "Graphs"]


def test_saving_the_same_preferences_leaves_every_screen(qtbot) -> None:
    window = _reload(["Graphs", "Hand Viewer", "Session hands"], qtbot, unchanged=True)
    assert (window.closed, window.opened, window.warnings) == ([], [], [])
    assert window.config.file == "new", "the file is read all the same"


@pytest.mark.parametrize(("written", "unchanged"), [("same", True), ("other", False)])
def test_what_the_file_says_tells_whether_anything_changed(tmp_path, written, unchanged) -> None:
    path = tmp_path / "HUD_config.xml"
    path.write_text("same")
    window = MagicMock(config=SimpleNamespace(file=str(path)))
    content = _load_fpdb_method("_config_file_content")
    window._config_file_content = lambda: content(window)
    window.save_config.side_effect = lambda: bool(path.write_text(written))
    _load_fpdb_method("save_and_reload_config")(window)
    window.reload_config.assert_called_once_with(unchanged=unchanged)

    window.reload_config.reset_mock()
    window.save_config.side_effect = lambda: False
    _load_fpdb_method("save_and_reload_config")(window)
    window.reload_config.assert_not_called()
