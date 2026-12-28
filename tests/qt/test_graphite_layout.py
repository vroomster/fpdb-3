"""The Graphite layout: the look question, the navigation, the filter fields, the dashboard
and the hand written out beside the list."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QLabel, QPushButton, QVBoxLayout, QWidget

from fpdb_3_legacy import date_presets, looks, nav_sidebar
from fpdb_3_legacy.session_analytics import build_sessions

# pylint: disable=protected-access  # the controller's own steps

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


def test_the_fields_open_after_an_import_has_built_the_controls_again(fields, qtbot) -> None:
    """What a field's popup hides belongs to the panel, which an import replaces piece by piece."""
    row, filters = fields.row, fields.filters
    filters.criterion_rows["games"] = filters.cbGames["nl"]
    row.open(row.fields["games"])
    assert filters.heroList.isHidden()
    row.popup.close()
    assert not filters.heroList.isHidden()

    row.open(row.fields["games"])  # once more, and the import comes while it is open
    with qtbot.waitSignal(filters.heroList.destroyed):
        filters.heroList.deleteLater()
    filters.heroList = QComboBox(filters)
    row.popup.close()
    row.open_panel()
    assert row.popup.isVisible()


def test_a_choice_made_in_a_window_of_its_own_loads_the_report(fields) -> None:
    from fpdb_3_legacy.filter_fields import CHOICE_PROPERTY

    button = QPushButton("Choose hands", fields.filters)
    fields.row.open_panel()
    button.setProperty(CHOICE_PROPERTY, "AA")
    fields.row.edited_in_a_window()  # the panel is still open: it loads once it closes
    _settle()
    assert not fields.loads
    fields.row.popup.close()
    _settle()
    assert len(fields.loads) == 1

    button.setProperty(CHOICE_PROPERTY, "KK")
    fields.row.edited_in_a_window()  # the window took the panel's place
    _settle()
    assert len(fields.loads) == 2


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


def test_a_rate_adds_up_its_own_counts_not_the_hands() -> None:
    """One continuation bet in one chance and none in nine is 10%, however many hands each took."""
    from fpdb_3_legacy.ring_stats.controller import RingStatsController

    names = ["n", "conbet", "cbdone", "cbchance", "aggfac", "aggdone", "aggcalls", "pf3", "pf3done", "pf3chance"]
    rows = [(50, 100.0, 1, 1, 3.0, 3, 1, -999, 0, 0), (50, 0.0, 0, 9, 1.0, 9, 9, -999, None, None)]
    stats = RingStatsController._calculate_dashboard_kpis(object(), rows, names)
    assert stats["cbet"] == pytest.approx(10.0)
    assert stats["aggfac"] == pytest.approx(1.2)
    assert stats["pf3"] is None  # never a chance to
    assert stats["vpip"] is None


def test_the_report_gives_the_counts_behind_its_rates() -> None:
    from fpdb_3_legacy.sql_queries_player_detailed import player_detailed_report_queries

    for server in ("mysql", "postgresql", "sqlite"):
        query = player_detailed_report_queries(server)["playerDetailedStats"]
        for count in ("vpip", "pfr", "pf3", "cb"):
            assert f"AS {count}done\n" in query, (server, count)
            assert f"AS {count}chance\n" in query, (server, count)
        assert "AS aggcalls\n" in query, server


def test_unknown_stakes_have_no_win_rate_and_dilute_none() -> None:
    from fpdb_3_legacy.ring_stats.controller import RingStatsController

    names = ["n", "plposition", "bbper100", "bbhands"]
    rows = [(10, "0", 20.0, 10), (10, "0", None, 0), (5, "1", None, 0), (8, "2", 6.0, 2), (2, "2", 0.0, 2)]
    seats = RingStatsController._aggregate_positions(rows, names)
    assert seats["Btn"]["bb100"] == pytest.approx(20.0)
    assert seats["Btn"]["n"] == 20
    assert seats["1"]["bb100"] is None
    assert seats["2"]["bb100"] == pytest.approx(3.0)
    assert RingStatsController._calculate_dashboard_kpis(object(), rows[:2], names)["bb100"] == pytest.approx(20.0)


def test_a_new_selection_never_stands_beside_the_seats_of_the_last(qtbot) -> None:
    """The seats and sessions are cleared when a load starts: their queries may fail."""
    from fpdb_3_legacy.ring_stats.controller import RingStatsController

    controller = RingStatsController(MagicMock(), MagicMock(), MagicMock(), async_mode=False)
    seen: list[Any] = []
    controller.position_data_ready.connect(lambda seats: seen.append(("seats", seats)))
    controller.sessions_ready.connect(lambda sessions: seen.append(("sessions", sessions)))
    controller._run_query = lambda name, _sql, _callback: seen.append(name)
    controller._get_refined_sql = controller._get_refined_sql_profit = lambda *_args, **_kwargs: ""
    controller._get_refined_sql_sessions = lambda *_args, **_kwargs: ""
    filters = MagicMock()
    filters.getSites.return_value = {"PokerStars": True}
    filters.getLimits.return_value = ["100nl"]
    filters.get_selected_players.return_value = [("PokerStars", 7)]
    filters.getGroups.return_value = []
    controller.refresh_all(filters)
    assert seen[:2] == [("seats", {}), ("sessions", [])]
    assert {"positions", "sessions", "summary"} <= {entry for entry in seen if isinstance(entry, str)}


def _seat(hands: int, bb100: float = 0.0) -> dict[str, Any]:
    return {"n": hands, "vpip": 20.0, "pfr": 10.0, "bb100": bb100, "net_by_currency": {"USD": 1.0}}


@pytest.mark.parametrize(
    ("stored", "shown"),
    [
        # Every code setPositions stores counts back from the button: 1 is the cutoff.
        ({"0": 1, "1": 2, "2": 3, "3": 4, "S": 5, "B": 6}, {"Btn": 1, "CO": 2, "MP": 3, "UTG": 4, "SB": 5, "BB": 6}),
        (
            {"Btn": 1, "1": 2, "2": 3, "3": 4, "4": 5, "5": 6, "6": 7, "7": 8, "SB": 9, "BB": 10},
            {"Btn": 1, "CO": 2, "HJ": 3, "MP+1": 4, "MP": 5, "UTG+1": 6, "UTG": 15, "SB": 9, "BB": 10},
        ),
        ({"SB": 3, "BB": 4}, {"SB": 3, "BB": 4}),
        ({"SB": 3, "Btn": 4}, {"SB": 3, "Btn": 4}),  # a table of three or more, not heads-up
        ({"BB": 3, "1": 4}, {"BB": 3, "CO": 4}),
    ],
)
def test_every_hand_is_listed_once_under_its_seat(qtbot, stored, shown) -> None:
    from fpdb_3_legacy.ring_stats.views.dashboard_view import POSITION_ORDER
    from fpdb_3_legacy.ring_stats.views.positional_view import PositionalTab

    tab = PositionalTab()
    qtbot.addWidget(tab)
    tab.update_position_data({code: _seat(hands) for code, hands in stored.items()})
    assert {seat: stats["n"] for seat, stats in tab.seat_stats.items()} == shown
    assert set(tab.seat_stats) <= set(POSITION_ORDER)


def test_two_codes_on_one_seat_are_added_by_hands(qtbot) -> None:
    from fpdb_3_legacy.ring_stats.views.positional_view import PositionalTab

    tab = PositionalTab()
    qtbot.addWidget(tab)
    tab.update_position_data({"6": _seat(10, 30.0), "7": _seat(20, 0.0)})
    assert tab.seat_stats["UTG"]["bb100"] == pytest.approx(10.0)
    assert tab.seat_stats["UTG"]["net_by_currency"] == {"USD": 2.0}


def test_all_players_list_no_sessions(qtbot) -> None:
    """The sessions are the chosen player's: beside everyone's results they are not shown."""
    from fpdb_3_legacy.ring_stats.controller import RingStatsController
    from fpdb_3_legacy.ring_stats.views.dashboard_view import DashboardTab

    tab = DashboardTab()
    qtbot.addWidget(tab)
    tab.update_sessions(build_sessions([(1, 1_700_000_000, 100, 0, 100, "USD")]))
    assert not tab.sessions_section.isHidden()

    controller = RingStatsController(MagicMock(), MagicMock(), MagicMock(), async_mode=False)
    controller.sessions_ready.connect(tab.update_sessions)
    queries: list[str] = []
    controller._run_query = lambda name, _sql, _callback: queries.append(name)
    controller._get_refined_sql = controller._get_refined_sql_profit = lambda *_args, **_kwargs: ""
    controller._get_refined_sql_sessions = lambda *_args, **_kwargs: ""
    filters = MagicMock()
    filters.getSites.return_value = {"PokerStars": True}
    filters.getLimits.return_value = ["100nl"]
    filters.get_selected_players.return_value = [("PokerStars", 7)]
    filters.getGroups.return_value = ["allplayers"]
    controller.refresh_all(filters)
    assert "sessions" not in queries
    assert tab.sessions_section.isHidden()

    filters.getGroups.return_value = []
    controller.refresh_all(filters)
    assert "sessions" in queries


def test_session_dates_are_compared_as_times_on_every_server() -> None:
    """The bounds carry a time: a date written as text sorts before the first day's (MySQL)."""
    from fpdb_3_legacy.sql_queries_session_stats import session_stats_queries

    for server in ("mysql", "postgresql", "sqlite"):
        assert "h.startTime <datestest>" in session_stats_queries(server)["sessionStats"], server


def test_the_style_bar_does_not_call_a_check_a_fold(qtbot) -> None:
    from fpdb_3_legacy.ring_stats.views.widgets import StyleBar

    bar = StyleBar()
    qtbot.addWidget(bar)
    bar.set_values(0.0, 0.0)
    assert "Folds and checks&nbsp;100%" in bar.text.text()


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


def _played_hand() -> Any:
    """Hero raises, one folds, the last calls; a bet on the flop takes it."""
    from decimal import Decimal

    streets = ["BLINDSANTES", "PREFLOP", "FLOP", "TURN", "RIVER"]
    cards = {"Hero": ["Ah", "Kh"], "<Villain>": ["Qs", "Qd"]}
    d = Decimal
    return SimpleNamespace(
        handid="77",
        hero="Hero",
        sitename="Room",
        tablename="Elnath",
        maxseats=3,
        buttonpos=1,
        gametype={"base": "hold", "category": "holdem", "currency": "USD", "type": "ring", "bb": "1"},
        players=[[1, "Hero", "100", "0"], [2, "Quiet", "100", "S"], [3, "<Villain>", "100", "B"]],
        allStreets=streets,
        actionStreets=streets,
        board={"FLOP": ["2h", "3h", "4h"]},
        actions={
            "BLINDSANTES": [("Quiet", "small blind", d("0.5"), False), ("<Villain>", "big blind", d(1), False)],
            "PREFLOP": [
                ("Hero", "raises", d(2), d(3), d(1), False),
                ("Quiet", "folds"),
                ("<Villain>", "calls", d(2), False),
            ],
            "FLOP": [("<Villain>", "checks"), ("Hero", "bets", d(4), False), ("<Villain>", "folds")],
            "TURN": [],
            "RIVER": [],
        },
        collectees={"Hero": d("6.5")},
        pot=SimpleNamespace(returned={"Hero": d(4)}, pots=[]),
        totalpot=d("6.5"),
        net_collected={"Hero": d("3.5")},
        join_holecards=lambda player, asList: cards.get(player, ["0x", "0x"]),  # noqa: N803 - the hand's own name
        get_player_position=lambda player: {"Hero": "0", "<Villain>": "B"}.get(player, "S"),
    )


@pytest.fixture
def pane(qtbot) -> Any:
    from fpdb_3_legacy.hand_preview import HandPreview

    preview = HandPreview(lambda _cards: QPixmap(30, 42))
    qtbot.addWidget(preview)
    preview.resize(560, 700)
    preview.show()
    return preview


def test_a_hand_opens_on_its_result_and_steps_back_to_its_start(pane, qtbot) -> None:
    pane.show_hand(_played_hand(), "Hero", str, to_review=True)
    assert not pane.review_button.isEnabled()
    _settle()
    texts = [label.text() for label in pane.findChildren(QLabel) if not label.isHidden()]
    assert "Won $3.50" in texts
    assert any("&lt;Villain&gt;" in text for text in texts)  # a name is text, never markup
    table = pane.table
    assert table.step == table.steps.last
    assert "2h 3h 4h" in table.described() and "Hero: wins $6.50" in table.described()
    assert not pane.next_button.isEnabled()

    table.go_to(0)  # the blinds are already in
    assert "Pot $1.50" in table.described() and "2h" not in table.described()
    assert not pane.back_button.isEnabled()
    qtbot.mouseClick(pane.next_button, Qt.MouseButton.LeftButton)
    assert "Hero: raises" in table.described() and "Pot $4.50" in table.described()


def test_the_result_counts_a_pooled_ante_as_the_stored_profit_does(pane) -> None:
    from decimal import Decimal

    hand = _played_hand()
    hand.net_collected = {"Hero": Decimal(-100)}
    hand.pot.common = {"Hero": Decimal(10)}
    pane.show_hand(hand, "Hero", str, hand_id=5)
    assert any(label.text() == "Lost $110.00" for label in pane.findChildren(QLabel))
    assert pane.hand_id == 5

    hand.splashWinnings = {"Hero": 2.5}
    pane.show_hand(hand, "Hero", str)
    assert any(label.text() == "Lost $107.50" for label in pane.findChildren(QLabel))
    hand.pot.stp = Decimal(3)  # already in the pot collected
    pane.show_hand(hand, "Hero", str)
    assert any(label.text() == "Lost $110.00" for label in pane.findChildren(QLabel))
    pane.clear()
    assert pane.hand_id is None


def test_clicking_an_action_puts_it_on_the_table_and_marks_it(pane, qtbot) -> None:
    pane.show_hand(_played_hand(), "Hero", str)
    bet = next(line for line in pane._lines if any("bets" in label.text() for label in line.findChildren(QLabel)))
    qtbot.mouseClick(bet, Qt.MouseButton.LeftButton)
    assert "Hero: bets" in pane.table.described() and "Pot $10.50" in pane.table.described()
    assert [line for line in pane._lines if line.property("current")] == [bet]
    pane.table.grab()  # and it can be drawn


def test_playing_runs_from_the_start_to_the_result(pane, qtbot) -> None:
    pane.show_hand(_played_hand(), "Hero", str)
    pane._timer.setInterval(1)
    qtbot.mouseClick(pane.play_button, Qt.MouseButton.LeftButton)
    assert pane.playing and pane.table.step == 0
    qtbot.waitUntil(lambda: not pane.playing, timeout=2000)
    assert pane.table.step == pane.table.steps.last
    pane.play(True)
    pane.show_hand(_played_hand(), "Hero", str)
    assert not pane.playing  # another hand does not start by itself


def test_a_hand_that_cannot_be_stepped_through_is_still_written_out(pane, qtbot) -> None:
    pane.show_hand(_hand(), "Hero", str)  # it carries no stacks, streets or pot
    assert pane.table.steps is None and not pane.table.isVisible()
    assert any("raises to" in label.text() for label in pane.findChildren(QLabel))
    with qtbot.waitSignal(pane.replayRequested):
        qtbot.mouseClick(pane.replay_button, Qt.MouseButton.LeftButton)


def test_the_actions_go_beside_the_table_in_a_wide_pane(pane) -> None:
    from PySide6.QtWidgets import QBoxLayout

    pane.show_hand(_played_hand(), "Hero", str)
    assert pane._middle.direction() == QBoxLayout.Direction.TopToBottom
    pane.resize(900, 700)
    _settle()
    assert pane._middle.direction() == QBoxLayout.Direction.LeftToRight


def test_the_actions_have_their_height_at_once(pane) -> None:
    pane.show()
    _settle()
    for _again in range(2):
        pane.show_hand(_played_hand(), "Hero", str)
        assert all(line.height() >= line.minimumSizeHint().height() for line in pane._lines)


@pytest.mark.parametrize("players", range(2, 11))
def test_no_two_hands_overlap_around_the_table(players) -> None:
    from PySide6.QtCore import QPointF, QRectF

    from fpdb_3_legacy.GuiReplayer import seat_anchors
    from fpdb_3_legacy.hand_table import CROWDED, DESIGN, HandTable

    half = QPointF(DESIGN.width() / 2, DESIGN.height() / 2)
    width, height = (104, 42) if players >= CROWDED else (122, 46)
    panels = []
    for anchor in seat_anchors(players):
        panel = QRectF(0, 0, width, height)
        panel.moveCenter(QPointF(anchor.x * (half.x() - width / 2 - 4), anchor.y * (half.y() - height / 2 - 4)))
        panels.append(panel)
    areas = HandTable._card_areas([["Ah", "Kh"]] * players, panels, half)
    for seat, area in enumerate(areas):
        others = [rect for other in range(players) if other != seat for rect in (areas[other], panels[other])]
        assert not any(area.intersects(rect) for rect in others)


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
