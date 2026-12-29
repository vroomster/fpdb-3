"""Report queries that read SwC chips in dollars, run on a small SQLite database."""

from __future__ import annotations

import math
import re
import sqlite3
from datetime import datetime

import pytest

from fpdb_3_legacy.sql_queries_cash_profit import cash_profit_queries, period_results_queries
from fpdb_3_legacy.sql_queries_player_detailed import player_detailed_report_queries
from fpdb_3_legacy.sql_queries_session_stats import session_stats_queries
from fpdb_3_legacy.tourney_results import BY_BUYIN, TourneyResult, chip_day, group_results, summarize
from fpdb_3_legacy.tourney_results import in_usd as tourneys_in_usd
from fpdb_3_legacy.usd_conversion import chip_days_query, in_usd

SQLITE = 4
RATES = {"2026-12-28": 0.05, "2026-12-29": 0.04}


class _Variance:
    def __init__(self) -> None:
        self.values: list[float] = []

    def step(self, value: float) -> None:
        self.values.append(value)

    def finalize(self) -> float:
        mean = sum(self.values) / len(self.values)
        return sum((v - mean) ** 2 for v in self.values) / len(self.values)


@pytest.fixture
def db():
    """-1000 chips on the 28th, +500 on the 29th, +300 in 2018, and +$20 at another room."""
    connection = sqlite3.connect(":memory:")
    connection.create_aggregate("variance", 1, _Variance)
    connection.create_function("sqrt", 1, math.sqrt)
    connection.create_function("floor", 1, math.floor)
    connection.create_function("mod", 2, lambda a, b: a % b)
    columns = set()
    templates = (
        player_detailed_report_queries("sqlite")["playerDetailedStats"],
        *cash_profit_queries().values(),
        *period_results_queries().values(),
    )
    for query in templates:
        columns |= {name.lower() for name in re.findall(r"\bhp\.(\w+)", query)}
    columns -= {"handid", "playerid", "totalprofit", "allinev", "rake", "splashwinnings", "tourneysplayersid"}
    extra = ", ".join(f"{name} INT DEFAULT 1" for name in sorted(columns))
    connection.executescript(f"""
        CREATE TABLE Sites (id INTEGER PRIMARY KEY, name TEXT);
        INSERT INTO Sites VALUES (15, 'WinningPoker'), (23, 'SealsWithClubs');
        CREATE TABLE Players (id INTEGER PRIMARY KEY, name TEXT, siteId INT);
        INSERT INTO Players VALUES (1, 'hero', 15), (2, 'hero', 23);
        CREATE TABLE Gametypes (id INTEGER PRIMARY KEY, siteId INT, currency TEXT, type TEXT, base TEXT,
                                category TEXT, limitType TEXT, bigBlind INT, ante INT, fast INT);
        INSERT INTO Gametypes VALUES (1, 15, 'USD', 'ring', 'hold', 'holdem', 'nl', 200, 0, 0),
                                     (2, 23, 'mBTC', 'ring', 'hold', 'holdem', 'nl', 1000, 0, 0);
        CREATE TABLE Hands (id INTEGER PRIMARY KEY, gametypeId INT, startTime TEXT, seats INT);
        INSERT INTO Hands VALUES (1, 1, '2026-12-28 10:00:00', 6), (2, 2, '2026-12-28 10:05:00', 6),
                                 (3, 2, '2026-12-29 00:10:00', 6), (4, 2, '2018-05-01 10:00:00', 6);
        CREATE TABLE HandsPlayers (handId INT, playerId INT, totalProfit INT, allInEV INT, rake INT,
                                   splashWinnings INT, tourneysPlayersId INT, {extra});
        INSERT INTO HandsPlayers (handId, playerId, totalProfit, allInEV, rake, splashWinnings)
        VALUES (1, 1, 2000, 2000, 100, 0), (2, 2, -100000, -50000, 1000, 0),
               (3, 2, 50000, 50000, 0, 0), (4, 2, 30000, 30000, 0, 0);
    """)
    return connection


def _fill(query: str) -> str:
    replacements = {
        "<player_test>": "(1, 2)",
        "<site_test>": "and gt.siteId in (15, 23)",
        "<startdate_test>": "2000-01-01",
        "<enddate_test>": "2030-01-01",
        "<datestest>": "between '2000-01-01' and '2030-01-01'",
        "<limit_test>": "AND ((gt.limitType = 'nl' and gt.bigBlind in (200,1000)))",
        "<gtbigBlind_test>": "AND ((gt.limitType = 'nl' and gt.bigBlind in (200,1000)))",
        "<game_test>": "and gt.category in ('holdem')",
        "<currency_test>": "AND gt.currency in ('USD', 'mBTC')",
        "<hgametypeId>": "p.name",
        "<playerName>": "p.name",
        "<position>": "gt.base",
        "<ampersand_s>": "%s",
    }
    if "pl.siteId in <site_test>" in query:
        replacements["<site_test>"] = "(15, 23)"
    query = query.replace("h.seats <seats_test>", "h.seats between 0 and 10")
    for mark, value in replacements.items():
        query = query.replace(mark, value)
    return re.sub(r"<\w+>", "", query)


def _rows(db, query: str) -> list[dict[str, object]]:
    cursor = db.execute(query)
    names = [column[0].lower() for column in cursor.description]
    return [dict(zip(names, row, strict=True)) for row in cursor]


def test_the_days_asked_for_are_the_ones_swc_was_played_on(db) -> None:
    days = {row[0] for row in db.execute(chip_days_query(SQLITE))}
    assert days == {"2026-12-28", "2026-12-29", "2018-05-01"}
    conditions = "AND hp.playerId IN (2) AND h.startTime >= '2026-12-29'"
    assert [row[0] for row in db.execute(chip_days_query(SQLITE, conditions))] == ["2026-12-29"]
    assert not db.execute(chip_days_query(SQLITE, "AND hp.playerId IN (1)")).fetchall()


def test_without_rates_a_query_is_untouched() -> None:
    query = _fill(session_stats_queries("sqlite")["sessionStats"])
    assert in_usd(query, {}, SQLITE) is query


def test_detailed_stats_convert_each_day_at_its_own_price(db) -> None:
    query = _fill(player_detailed_report_queries("sqlite")["playerDetailedStats"])
    native = {row["currency"]: row for row in _rows(db, query)}
    rows = {(row["name"], row["currency"]): row for row in _rows(db, in_usd(query, RATES, SQLITE))}

    assert rows["WinningPoker", "USD"]["net"] == native["USD"]["net"] == 20.0
    swc = rows["SealsWithClubs", "USD"]
    assert swc["n"] == 2
    assert swc["net"] == pytest.approx(-1000 * 0.05 + 500 * 0.04)
    assert swc["evnet"] == pytest.approx(-500 * 0.05 + 500 * 0.04)
    assert swc["rake"] == pytest.approx(10 * 0.05)
    assert swc["stakecurrency"] == "mBTC"
    assert swc["maxbigblind"] == 1000  # the stakes played, in chips
    # -100 BB and +50 BB, whatever the chips were worth.
    assert swc["bbper100"] == pytest.approx(100 * (-100 + 50) / 2)
    # 2018: a chip of unknown worth stays apart, in chips.
    assert rows["SealsWithClubs", "mBTC"]["net"] == 300.0


def test_the_chips_of_a_tournament_hand_are_not_converted(db) -> None:
    query = in_usd(_fill(player_detailed_report_queries("sqlite")["playerDetailedStats"]), RATES, SQLITE)
    before = {row["net"] for row in _rows(db, query) if row["currency"] == "USD"}
    db.executescript("""
        INSERT INTO Gametypes VALUES (3, 23, 'mBTC', 'tour', 'hold', 'holdem', 'nl', 1000, 0, 0);
        INSERT INTO Hands VALUES (5, 3, '2026-12-28 11:00:00', 6);
        INSERT INTO HandsPlayers (handId, playerId, totalProfit, allInEV, rake, splashWinnings, tourneysPlayersId)
        VALUES (5, 2, 50000, 50000, 0, 0, 9);
    """)
    assert {row["net"] for row in _rows(db, query) if row["currency"] == "USD"} == before


def test_graph_sessions_and_calendar_read_the_same_dollars(db) -> None:
    graph = _fill(cash_profit_queries()["getRingProfitAllHandsPlayerIdSiteInDollars"])
    by_hand = {row[0]: (row[1], row[5]) for row in db.execute(in_usd(graph, RATES, SQLITE))}
    expected = {1: (2000, "USD"), 2: (-5000, "USD"), 3: (2000, "USD"), 4: (30000, "mBTC")}
    assert by_hand == {hand: (pytest.approx(cents), code) for hand, (cents, code) in expected.items()}

    sessions = _fill(session_stats_queries("sqlite")["sessionStats"])
    calendar = _fill(period_results_queries()["periodResultsHands"])
    for query, profit, blind, currency in ((sessions, 2, 4, 5), (calendar, 2, 5, 6)):
        native = {row[0]: row for row in db.execute(query)}
        for row in db.execute(in_usd(query, RATES, SQLITE)):
            assert (row[profit], row[currency]) == by_hand[row[0]]
            before = native[row[0]]
            assert row[profit] / row[blind] == pytest.approx(before[profit] / before[blind])


def test_more_days_than_sqlite_allows_in_one_union(db) -> None:
    many = {
        f"{year}-{month:02}-{day:02}": 0.01
        for year in (2020, 2021, 2022)
        for month in range(1, 13)
        for day in range(1, 29)
    }
    graph = _fill(cash_profit_queries()["getRingProfitAllHandsPlayerIdSiteInDollars"])
    rows = db.execute(in_usd(graph, {**many, **RATES}, SQLITE)).fetchall()
    assert [row[5] for row in rows] == ["mBTC", "USD", "USD", "USD"]


@pytest.mark.parametrize(("server", "backend"), [("mysql", 2), ("postgresql", 3), ("sqlite", 4)])
def test_every_backend_converts_money_and_leaves_the_filters_alone(server, backend) -> None:
    queries = (
        player_detailed_report_queries(server)["playerDetailedStats"],
        session_stats_queries(server)["sessionStats"],
        cash_profit_queries()["getRingProfitAllHandsPlayerIdSiteInDollars"],
        period_results_queries()["periodResultsHands"],
    )
    for template in queries:
        query = in_usd(_fill(template), RATES, backend)
        assert query.count("LEFT JOIN (SELECT '2026-12-28' AS day") == 1
        assert not re.search(r"hp\.(totalProfit|allInEV|rake)\b(?! \* COALESCE)", query)
        assert "AND gt.currency in ('USD', 'mBTC')" in query
        assert "gt.bigBlind in (200,1000)" in query


def _tourney(**values) -> TourneyResult:
    fields = {
        "tourney_id": 1, "tourney_no": 1, "tourney_type_id": 1, "player_id": 1, "player_name": "hero",
        "site": "SealsWithClubs", "currency": "mBTC", "buy_in": 100.0, "fee": 10.0, "prize": 500.0,
        "bounties": 0.0, "start": datetime(2026, 12, 28, 23, 0),
    }  # fmt: skip
    return TourneyResult(**{**fields, **values})


def test_tournaments_are_converted_by_the_day_they_started() -> None:
    other_room = _tourney(tourney_id=2, site="WinningPoker", currency="USD", prize=0.0)
    undated = _tourney(tourney_id=3, start=None)
    results = tourneys_in_usd([_tourney(), other_room, undated], RATES)
    totals = summarize(results)
    assert totals["USD"].net == pytest.approx((500 - 110) * 0.05 - 110)
    assert totals["mBTC"].count == 1
    assert [chip_day(result) for result in (_tourney(), other_room, undated)] == ["2026-12-28", None, None]
    assert tourneys_in_usd([_tourney(prize=None)], RATES)[0].prize is None


def test_a_chip_buy_in_level_is_one_row_whatever_the_day_it_was_played() -> None:
    later = _tourney(tourney_id=2, start=datetime(2026, 12, 29, 20, 0))
    native = _tourney(tourney_id=3, site="WinningPoker", currency="USD", buy_in=5.0, fee=0.5)
    rates = {"2026-12-28": 0.05, "2026-12-29": 0.06}
    groups = group_results(BY_BUYIN, tourneys_in_usd([_tourney(), later, native], rates))
    assert [group.key for group in groups] == [("USD", 110.0, "mBTC"), ("USD", 5.5)]
    assert groups[0].summary.cost == pytest.approx(110 * 0.05 + 110 * 0.06)
