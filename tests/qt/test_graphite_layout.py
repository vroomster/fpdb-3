"""The Graphite layout: the look question, the navigation, the filter fields, the dashboard
and the hand written out beside the list."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QLabel, QVBoxLayout, QWidget

from fpdb_3_legacy import date_presets, looks, nav_sidebar
from fpdb_3_legacy.session_analytics import build_sessions

pytestmark = pytest.mark.qt


# -- the look question ---------------------------------------------------------


class _Config:
    def __init__(self, chosen: bool = False) -> None:
        self.chosen = chosen

    def is_look_chosen(self) -> bool:
        return self.chosen

    def set_look_chosen(self) -> None:
        self.chosen = True


class _Themes:
    def __init__(self, theme: str) -> None:
        self.theme = theme
        self.saved = theme

    def get_qt_material_theme(self) -> str:
        return self.theme

    def set_qt_material_theme(self, theme: str, save: bool = True) -> bool:
        self.theme = theme
        if save:
            self.saved = theme
        return True


def test_the_three_looks_are_offered_and_graphite_is_marked(qtbot) -> None:
    dialog = looks.LookChooser()
    qtbot.addWidget(dialog)
    assert list(dialog.cards) == ["graphite.xml", "graphite_felt.xml", "graphite_ledger.xml"]
    assert dialog.theme == "graphite.xml"


def test_a_chosen_look_is_saved_and_not_asked_again(qtbot, monkeypatch) -> None:
    config, themes = _Config(), _Themes("dark_teal.xml")

    def pick_felt(dialog: looks.LookChooser) -> int:
        qtbot.addWidget(dialog)
        dialog.cards["graphite_felt.xml"].click()
        assert themes.theme == "graphite_felt.xml"  # shown at once
        assert themes.saved == "dark_teal.xml"  # and saved only by Continue
        return 1

    monkeypatch.setattr(looks.LookChooser, "exec", pick_felt)
    assert looks.ask_for_look(config, themes)
    assert themes.saved == "graphite_felt.xml"
    assert not looks.ask_for_look(config, themes)


def test_closing_the_question_keeps_the_theme_and_asks_again(qtbot, monkeypatch) -> None:
    config, themes = _Config(), _Themes("dark_teal.xml")
    monkeypatch.setattr(looks.LookChooser, "exec", lambda dialog: (qtbot.addWidget(dialog), 0)[1])
    assert not looks.ask_for_look(config, themes)
    assert (themes.theme, themes.saved) == ("dark_teal.xml", "dark_teal.xml")
    assert looks.needs_look_choice(config)


# -- the navigation ------------------------------------------------------------


def test_every_entry_opens_an_existing_screen() -> None:
    from pathlib import Path

    source = (Path(nav_sidebar.__file__).parent / "fpdb.pyw").read_text(encoding="utf-8")
    for group in nav_sidebar.NAVIGATION:
        for entry in group.entries:
            assert f"def {entry.handler}(" in source


def test_the_entry_of_the_screen_on_show_is_marked(qtbot) -> None:
    sidebar = nav_sidebar.NavSidebar()
    qtbot.addWidget(sidebar)
    entry = nav_sidebar.entry_for_tab("Graphs (2)")
    assert entry is not None and entry.handler == "tabGraphViewer"
    sidebar.set_current(entry)
    assert sidebar.button(entry).property("current") is True
    sidebar.set_current(None)
    assert sidebar.button(entry).property("current") is False
    with qtbot.waitSignal(sidebar.entryRequested) as asked:
        sidebar.button(entry).click()
    assert asked.args == [entry]


# -- the filter fields ---------------------------------------------------------


class _Filters(QWidget):
    """The controls a filter row reads, without a database behind them."""

    def __init__(self) -> None:
        super().__init__()
        self.display = {"Sites": True, "Games": True, "Limits": False}
        self.heroList = QComboBox()
        self.heroList.addItems(["Hero on Room", "Other on Room"])
        self.date_preset = QComboBox()
        self.date_preset.addItem("All history", "all")
        self.date_preset.addItem("Custom dates", date_presets.CUSTOM)
        self.cbSites = {"Room": QCheckBox("Room")}
        self.cbGames = {"nl": QCheckBox("No limit"), "pl": QCheckBox("Pot limit"), "fl": QCheckBox("Limit")}
        self.mirrors: list[Any] = []
        self.criterion_rows: dict[str, QWidget] = {}
        layout = QVBoxLayout(self)
        for control in (self.heroList, self.date_preset, *self.cbSites.values(), *self.cbGames.values()):
            layout.addWidget(control)
        for box in (*self.cbSites.values(), *self.cbGames.values()):
            box.setChecked(True)

    def _chip_groups(self) -> list[tuple[str, str, dict[str, QCheckBox], bool]]:
        return [("sites", "Sites", self.cbSites, False), ("games", "Games", self.cbGames, False)]

    @staticmethod
    def _offered_boxes(boxes: dict[str, QCheckBox], *, through_row: bool) -> list[str]:
        del through_row
        return list(boxes)

    def load_button(self) -> None:
        return None


@pytest.fixture
def fields(qtbot):
    from fpdb_3_legacy.filter_fields import FilterFields

    bar, filters, loads = QWidget(), _Filters(), []
    qtbot.addWidget(bar)
    row = FilterFields(filters, bar, filters, filters, QWidget(bar), lambda: loads.append(True))
    yield SimpleNamespace(row=row, filters=filters, loads=loads)
    row.popup.close()


def _settle() -> None:
    for _turn in range(3):
        QCoreApplication.processEvents()


def test_a_field_says_what_its_filter_holds(fields) -> None:
    assert list(fields.row.fields) == ["hero", "sites", "games", "period"]
    assert fields.row.fields["hero"].value == "Hero on Room"
    assert fields.row.fields["sites"].value == "Room"
    assert fields.row.fields["games"].value == "All"
    fields.filters.cbGames["fl"].setChecked(False)
    fields.row.update_values()
    assert fields.row.fields["games"].value == "2 selected"


def test_an_edit_loads_the_report_and_a_look_does_not(fields) -> None:
    fields.row.open_panel()
    fields.row.popup.close()
    _settle()
    assert not fields.loads
    fields.row.open_panel()
    fields.filters.cbGames["fl"].setChecked(False)
    fields.row.popup.close()
    _settle()
    assert len(fields.loads) == 1


def test_picking_a_player_loads_at_once(fields) -> None:
    from PySide6.QtWidgets import QMenu

    field = fields.row.fields["hero"]
    fields.row.open(field)
    menu = field.findChild(QMenu)
    menu.actions()[1].trigger()
    menu.close()
    _settle()
    assert field.value == "Other on Room"
    assert len(fields.loads) == 1


# -- the dashboard -------------------------------------------------------------


def test_the_dashboard_lists_seats_and_the_latest_sessions(qtbot) -> None:
    from fpdb_3_legacy.ring_stats.views.dashboard_view import RECENT_SESSIONS, DashboardTab

    tab = DashboardTab()
    qtbot.addWidget(tab)
    tab.update_data({"hands": 10, "net": 5.0, "currency": "USD", "vpip": 25.0, "pfr": 10.0, "bb100": 12.34}, [1.0])
    assert tab.card_bb100.value_label.text() == "+12.3"
    assert tab.card_wtsd.value_label.text() == "–"  # nothing to go by is not zero
    tab.refresh_theme({}, {})  # as the theme manager calls it, and the curve is still there
    assert len(tab.canvas.listDataItems()) == 1
    tab.update_positions({"BB": {"n": 4, "vpip": 1.0, "pfr": 1.0, "bb100": -3.0}, "UTG": {"n": 6, "bb100": None}})
    assert [tab.positions_table.item(row, 0).text() for row in range(2)] == ["UTG", "BB"]
    assert tab.positions_table.item(0, 4).text() == "–"

    day = 24 * 3600
    sessions = build_sessions([(n, 1_700_000_000 + n * day, 100 * n, 0, 100, "USD") for n in range(1, 9)])
    tab.update_sessions(sessions)
    assert tab.sessions_table.rowCount() == RECENT_SESSIONS
    assert tab.sessions_table.item(0, 3).text() == "+$8.00"  # the last one played comes first


def test_showdown_rates_count_only_the_hands_that_got_there() -> None:
    from fpdb_3_legacy.ring_stats.controller import _WeightedMean

    names = ["wmsd", "sawsd"]
    mean = _WeightedMean(names, "wmsd", share="sawsd")
    mean.add((50.0, 10.0), 100)  # ten hands shown down
    mean.add((100.0, 30.0), 100)  # thirty
    mean.add((-999, 0.0), 500)  # none: no chance to win one
    assert mean.value() == pytest.approx(87.5)
    assert _WeightedMean(names, "missing").value() is None


# -- the hand beside the list --------------------------------------------------


def _hand() -> Any:
    return SimpleNamespace(
        handid="77",
        gametype={"base": "hold", "currency": "USD"},
        players=[[1, "Hero", 100, "0"], [2, "<Villain>", 100, "B"], [3, "Quiet", 100, "S"]],
        actionStreets=["BLINDSANTES", "PREFLOP", "FLOP"],
        board={"FLOP": ["2h", "3h", "4h"]},
        actions={
            "BLINDSANTES": [("Quiet", "small blind", 0.5, False)],
            "PREFLOP": [
                ("A", "folds"),
                ("B", "folds"),
                ("Hero", "raises", 2.0, 3.0, 1.0, False),
                ("Quiet", "folds"),
                ("<Villain>", "calls", 2.0, True),
            ],
            "FLOP": [],
        },
        net_collected={"Hero": 4.5},
        join_holecards=lambda player, asList: {  # noqa: N803 - the hand's own name
            "Hero": ["Ah", "Kh"],
            "<Villain>": ["Qs", "Qd"],
        }.get(player, ["0x", "0x"]),
        get_player_position=lambda player: {"Hero": "0", "<Villain>": "B"}.get(player),
    )


def test_actions_are_worded_and_folds_in_a_row_share_a_line() -> None:
    from fpdb_3_legacy.hand_preview import action_lines

    assert action_lines(_hand().actions["PREFLOP"], "Hero") == [
        ("2 players", "fold", None),
        ("Hero", "raises to", 3.0),
        ("Quiet", "folds", None),
        ("<Villain>", "calls, all in", 2.0),
    ]


def test_the_preview_shows_the_cards_that_were_shown(qtbot) -> None:
    from fpdb_3_legacy.hand_preview import HandPreview

    drawn: list[str] = []

    def draw(cards: str) -> QPixmap:
        drawn.append(cards)
        return QPixmap(30, 42)

    preview = HandPreview(draw)
    qtbot.addWidget(preview)
    preview.show_hand(_hand(), "Hero", lambda position: str(position), to_review=True)
    assert drawn == ["Ah Kh", "Qs Qd", "2h 3h 4h"]
    texts = [label.text() for label in preview.findChildren(QLabel) if not label.isHidden()]
    assert "+$4.50" in texts
    assert any("&lt;Villain&gt;" in text for text in texts)  # a name is text, never markup
    assert not preview.review_button.isEnabled()
    with qtbot.waitSignal(preview.replayRequested):
        qtbot.mouseClick(preview.replay_button, Qt.MouseButton.LeftButton)


def test_the_flat_sheet_is_only_for_the_themes_made_for_it(monkeypatch) -> None:
    from fpdb_3_legacy.ThemeManager import FPDB_THEME_END, ThemeManager

    assert QApplication.instance() is not None
    manager = ThemeManager()
    monkeypatch.setattr(manager, "_active_theme_roles", dict)
    plain = manager.build_legacy_app_stylesheet()
    monkeypatch.setattr(manager, "_active_theme_roles", lambda: {"surface": "#16181b"})
    flat = manager.build_legacy_app_stylesheet()
    assert "navEntry" in plain and "navEntry" in flat
    assert "QTabWidget#screens::pane" in flat and "QTabWidget#screens::pane" not in plain
    assert flat.count(FPDB_THEME_END) == 1 and flat.rstrip().endswith(FPDB_THEME_END)


def test_a_room_with_no_name_of_ones_own_is_not_offered_beside_a_named_player(qtbot) -> None:
    """A report opens on a player who has hands, not on the first enabled room's placeholder."""
    from PySide6.QtWidgets import QGroupBox

    from fpdb_3_legacy.Filters import Filters

    def offered(names: dict[str, list[str]]) -> list[str]:
        filters = Filters.__new__(Filters)
        QWidget.__init__(filters)
        qtbot.addWidget(filters)
        filters.conf = SimpleNamespace(get_supported_sites=lambda: list(names), get_hero_aliases=names.__getitem__)
        filters.leHeroes, filters.phh_players, filters.cbGroups = {}, [], {}
        frame = QGroupBox()
        qtbot.addWidget(frame)
        filters.fillPlayerFrame(frame, {})
        return [filters.heroList.itemText(index) for index in range(filters.heroList.count())]

    placeholder = "YOUR SCREEN NAME HERE"
    assert offered({"PokerStars": [placeholder], "WinningPoker": ["Hero"]}) == ["Hero on WinningPoker"]
    assert offered({"PokerStars": [placeholder]}) == [f"{placeholder} on PokerStars"]
