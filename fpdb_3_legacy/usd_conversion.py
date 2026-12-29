"""Cash-game report queries with SwC chips turned into dollars.

The reports keep one total per currency and never add two of them. In a combined
view of several rooms, SwC hands are read in dollars instead, each at the bitcoin
price of its day (see ``btc_prices``), so they add up with the dollar rooms.

``in_usd`` rewrites a finished report query rather than the templates: without
prices the query comes back untouched, so a single room reads exactly as before.
In the rewritten one a hand of a priced day has its money multiplied by that
day's rate and "USD" as its currency; any other hand keeps its own. Big-blind
figures divide by a blind multiplied by the same rate, and do not change.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from fpdb_3_legacy.btc_prices import SWC_CURRENCY, SWC_SITE

USD = "USD"

_RATE = "COALESCE(fx.rate, 1.0)"
_CURRENCY = f"CASE WHEN fx.rate IS NOT NULL THEN '{USD}' ELSE gt.currency END"

_GAMETYPES_JOIN = re.compile(r"inner\s+join\s+gametypes\s+gt\s+on\s*\(gt\.id\s*=\s*h\.gametypeid\)", re.IGNORECASE)
_MONEY = re.compile(r"\bhp\.(?:totalProfit|allInEV|rake|splashWinnings)\b")
# The blind a result is divided by, and the one a report reads beside the currency to divide
# by itself. The stakes filter and the stakes label keep the blind that was posted.
_BLIND = re.compile(r"\bgt\.bigBlind\b(?=\s*\+\s*0\.0|\s*,\s*gt\.currency\b)")
_NAMED_CURRENCY = re.compile(r"\bgt\.currency\s+AS\s+currency\b", re.IGNORECASE)
# The currency read or grouped by, not the one the currency filter compares.
_READ_CURRENCY = re.compile(r"\bgt\.currency\b(?!\s+in\b)", re.IGNORECASE)
_GROUP_BY = re.compile(r"\bgroup\s+by\s+hgametypeId\b", re.IGNORECASE)

#: SQLite refuses more than 500 terms in one UNION.
_ROWS_PER_UNION = 400

# Database.MYSQL_INNODB, PGSQL and SQLITE.
_DAY_SQL = {
    2: "CAST(DATE(h.startTime) AS CHAR)",
    3: "CAST(CAST(h.startTime AS DATE) AS TEXT)",
    4: "SUBSTR(h.startTime, 1, 10)",
}


def day_sql(backend: int) -> str:
    """The UTC day of ``h.startTime`` as ``YYYY-MM-DD`` text."""
    return _DAY_SQL[backend]


def chip_days_query(backend: int, conditions: str = "") -> str:
    """The days of the SwC cash hands that ``conditions`` (on h, hp and gt) select."""
    return f"""
        SELECT DISTINCT {day_sql(backend)}
        FROM Hands h
        INNER JOIN HandsPlayers hp ON (hp.handId = h.id)
        INNER JOIN Gametypes gt ON (gt.id = h.gametypeId)
        INNER JOIN Sites s      ON (s.id = gt.siteId)
        WHERE gt.type = 'ring' AND gt.currency = '{SWC_CURRENCY}' AND s.name = '{SWC_SITE}'
        {conditions}"""


def _rates_table(rates: Mapping[str, float]) -> str:
    rows = [f"SELECT '{day}' AS day, {rate:.12f} AS rate" for day, rate in sorted(rates.items())]
    unions = [" UNION ALL ".join(rows[at : at + _ROWS_PER_UNION]) for at in range(0, len(rows), _ROWS_PER_UNION)]
    if len(unions) == 1:
        return unions[0]
    return " UNION ALL ".join(f"SELECT day, rate FROM ({union}) fx{index}" for index, union in enumerate(unions))


def in_usd(query: str, rates: Mapping[str, float], backend: int) -> str:
    """``query`` with the SwC hands of the days in ``rates`` (dollars per chip) in dollars."""
    if not rates:
        return query
    join = _GAMETYPES_JOIN.search(query)
    if join is None:
        msg = "the query does not join Gametypes: its amounts cannot be converted"
        raise ValueError(msg)
    query = _BLIND.sub(lambda match: f"({match.group()} * {_RATE})", query)
    query = _MONEY.sub(lambda match: f"({match.group()} * {_RATE})", query)
    # The stakes of a row are in the room's chips even where its results are in dollars.
    query = _NAMED_CURRENCY.sub("<currency> AS currency, min(<played>) AS stakecurrency", query)
    query = _READ_CURRENCY.sub("<currency>", query)
    query = _GROUP_BY.sub(lambda match: f"{match.group()}, <currency>", query)
    query = query.replace("<currency>", _CURRENCY).replace("<played>", "gt.currency")
    # Cash hands only: the chips of a tournament hand are not money won or lost.
    rates_join = (
        f"{join.group()}\n LEFT JOIN ({_rates_table(rates)}) fx"
        f" ON (fx.day = {day_sql(backend)} AND gt.type = 'ring' AND gt.currency = '{SWC_CURRENCY}'"
        f" AND gt.siteId IN (SELECT id FROM Sites WHERE name = '{SWC_SITE}'))"
    )
    return _GAMETYPES_JOIN.sub(lambda _match: rates_join, query, count=1)
