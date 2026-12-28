"""The replayer's window draws the card table of the Hands screen, and follows its own controls."""

# pylint: disable=redefined-outer-name  # pytest fixtures

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from fpdb_3_legacy.GuiReplayer import GuiReplayer
from fpdb_3_legacy.hand_table import HandTable

pytestmark = [pytest.mark.qt, pytest.mark.disposes_windows]

HAND = Path(__file__).resolve().parents[1] / "fixtures" / "hands" / "pokerstars" / "holdem" / "cash_nl_6max.txt"


@pytest.fixture
def replayer(qtbot, importer, fresh_db, legacy_config, tmp_path, monkeypatch):
    monkeypatch.setattr(legacy_config, "save", lambda *_args, **_kwargs: None)
    copy = tmp_path / HAND.name
    copy.write_bytes(HAND.read_bytes())
    importer.addImportFile(str(copy), "PokerStars")
    importer.runImport()
    cursor = fresh_db.get_cursor()
    cursor.execute("SELECT id FROM Hands")
    (hand_id,) = cursor.fetchone()
    window = GuiReplayer(legacy_config, fresh_db.sql, MagicMock(), [hand_id], db=fresh_db)
    qtbot.addWidget(window)
    window.show()
    window.play_hand(0)
    yield window
    window.close()


def _faces(replayer: GuiReplayer) -> dict[str, list[str]]:
    """The cards in front of each other player, as the table draws them."""
    table = replayer.canvas
    players = table._frame.players  # pylint: disable=protected-access
    return {
        player.name: table._cards_of(player)  # pylint: disable=protected-access
        for player in players
        if player.name != replayer.Heroes
    }


def test_the_table_shows_the_step_of_the_slider(replayer) -> None:
    assert isinstance(replayer.canvas, HandTable)
    for index in (3, replayer.stateSlider.maximum(), 0):
        replayer.stateSlider.setValue(index)
        assert replayer.canvas.step == index


def test_the_other_cards_stay_down_until_the_end_unless_asked_for(replayer) -> None:
    assert replayer.showCards.isChecked()
    replayer.stateSlider.setValue(0)
    assert all(set(cards) == {"0x"} for cards in _faces(replayer).values())

    replayer.stateSlider.setValue(replayer.stateSlider.maximum())
    shown = [name for name, cards in _faces(replayer).items() if cards and "0x" not in cards]
    assert shown, "the hand has a showdown"

    replayer.showCards.setChecked(False)
    replayer.stateSlider.setValue(0)
    assert all("0x" not in _faces(replayer)[name] for name in shown)


def test_the_table_writes_big_blinds_when_asked(replayer) -> None:
    replayer.stateSlider.setValue(3)
    assert "BB" not in replayer.canvas.described().splitlines()[0]

    replayer.bb_amounts_box.setChecked(True)

    assert replayer.canvas.described().splitlines()[0].endswith("BB")


def test_the_seats_leave_room_for_the_hud_only_while_it_is_on(replayer, monkeypatch) -> None:
    monkeypatch.setattr(GuiReplayer, "_hud_guard_reason", lambda _self: "not here")
    assert replayer.canvas.room.isNull()
    replayer.dynamic_hud_box.setChecked(True)
    assert not replayer.canvas.room.isNull()
    replayer.dynamic_hud_box.setChecked(False)
    assert replayer.canvas.room.isNull()
