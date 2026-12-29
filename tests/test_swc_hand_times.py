"""SwC hand times are stored as the UTC times the file states.

The header reads "... - 2026/11/08 19:00:00 UTC", but the parser converted it
from Eastern time, so every hand was stored five hours late (four in summer).
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from fpdb_3_legacy.Configuration import Config
from fpdb_3_legacy.SealsWithClubsToFpdb import SealsWithClubs

HAND = """SwCPoker Hand #305160002: {game} (0.02/0.04) - {when}
Table '{table}'(299672900) 6-max (Real Money) Seat #1 is the button
Seat 1: Player0 (10 in chips)
Seat 2: Hero (10 in chips)
Player0: posts small blind 0.02
Hero: posts big blind 0.04
*** HOLE CARDS ***
Dealt to Hero [2h 5d]
Player0: folds
Uncalled bet (0.02) returned to Hero
*** SHOW DOWN ***
Hero: doesn't show hand
Hero collected 0.04 from pot
*** SUMMARY ***
Total pot 0.04 | Rake 0
Seat 1: Player0 (button) (small blind) folded before Flop
Seat 2: Hero (big blind) collected (0.04)
"""

CASH = {"game": " Hold'em No Limit", "table": "No-Rake Micro Stakes #1"}
TOURNEY = {
    "game": "Tournament (Freeroll [10 Chips])#305147875, 0+0 Hold'em No Limit - Level I",
    "table": "305147875 1",
}


def _start_time(tmp_path: Path, when: str, kind: dict[str, str]) -> datetime:
    path = tmp_path / "swc_time.txt"
    path.write_text(HAND.format(when=when, **kind), encoding="utf-8")
    hhc = SealsWithClubs(config=Config(), in_path=str(path), autostart=True)
    assert hhc.numErrors == 0, hhc.parsing_issues
    (hand,) = hhc.getProcessedHands()
    return hand.startTime


@pytest.mark.parametrize("kind", [CASH, TOURNEY], ids=["cash", "tournament"])
@pytest.mark.parametrize(
    ("when", "expected"),
    [
        ("2026/12/02 5:31:29 UTC", datetime(2026, 12, 2, 5, 31, 29, tzinfo=UTC)),
        ("2026/07/02 5:31:29 UTC", datetime(2026, 7, 2, 5, 31, 29, tzinfo=UTC)),
        ("2026/12/02 5:31:29", datetime(2026, 12, 2, 5, 31, 29, tzinfo=UTC)),
        ("2026/12/02 5:31:29 ET", datetime(2026, 12, 2, 10, 31, 29, tzinfo=UTC)),
    ],
    ids=["winter", "summer", "no-zone", "named-zone"],
)
def test_the_stated_time_zone_is_used(tmp_path: Path, kind, when: str, expected: datetime) -> None:
    assert _start_time(tmp_path, when, kind) == expected
