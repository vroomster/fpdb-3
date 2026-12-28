"""The shared scene painter renders a prepared frame to a caller-owned QImage (#1112, #1115).

The hand-replay drawing lives in ``ReplayScenePainter``: it takes a caller-owned
``QPainter`` plus a prepared layout, frame, money and :class:`SceneOptions`, and reads
no widget, slider, database or timer.  That separation is what lets #1115 render
deterministic offscreen frames.  These tests render a real hand's frame to a ``QImage``
through the scene painter alone -- no widget paint device -- and check the result is
non-empty and byte-for-byte deterministic for a fixed set of prepared inputs.
"""

# pylint: disable=protected-access,redefined-outer-name  # pytest fixtures and the replayer's preparation hooks

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter

from fpdb_3_legacy.GuiReplayer import GuiReplayer, order_players_clockwise
from fpdb_3_legacy.replay_render import build_replay_model, frame_from_state
from fpdb_3_legacy.replay_scene import ReplayScenePainter
from fpdb_3_legacy.replayer_money import table_money
from tests.helpers.scene import paint_scene

pytestmark = pytest.mark.qt

SIZE = (1280, 800)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "hands" / "pokerstars" / "holdem"


@pytest.fixture
def config(legacy_config, monkeypatch):
    """The test configuration, with saving recorded instead of written over HUD_config.xml."""
    monkeypatch.setattr(legacy_config, "save", lambda *args, **kwargs: None)
    return legacy_config


@pytest.fixture
def hand(qtbot, config, importer, fresh_db, tmp_path):
    """A stored hand, read back as the replayer reads it."""
    copy = tmp_path / "cash_nl_6max.txt"
    copy.write_bytes((FIXTURES / copy.name).read_bytes())
    importer.addImportFile(str(copy), "PokerStars")
    importer.runImport()
    cursor = fresh_db.get_cursor()
    cursor.execute("SELECT id FROM Hands")
    (hand_id,) = cursor.fetchone()
    replayer = GuiReplayer(config, fresh_db.sql, MagicMock(), [hand_id], db=fresh_db)
    qtbot.addWidget(replayer)
    replayer.play_hand(0)
    return replayer.replay_model.hand


def _prepare(hand):
    """The scene of the showdown frame, prepared once: its options, layout, frame and money."""
    last = len(build_replay_model(hand, info="", hero_name=hand.hero).states) - 1
    state = build_replay_model(hand, info="", hero_name=hand.hero).states[last]
    frame = frame_from_state(hand, state)
    frame.players = order_players_clockwise(frame.players, hand.hero)
    painted = paint_scene(hand, last, SIZE, hero=hand.hero)
    return painted.options, painted.chips.layout, frame, table_money(state)


def _render(prepared) -> QImage:
    """Render a prepared bundle to a caller-owned QImage -- the #1115 image target."""
    options, layout, frame, money = prepared
    image = QImage(*SIZE, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    ReplayScenePainter(options).paint(painter, layout, frame, money)
    painter.end()
    return image


def _pixels(image: QImage) -> np.ndarray:
    """The image as an RGBA array in the premultiplied format the target uses."""
    converted = image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    width, height = converted.width(), converted.height()
    arr = np.frombuffer(bytes(converted.constBits()), dtype=np.uint8)
    arr = arr.reshape(height, converted.bytesPerLine())[:, : width * 4]
    return arr.reshape(height, width, 4)


def test_scene_painter_renders_a_frame_to_an_offscreen_image(hand) -> None:
    image = _render(_prepare(hand))

    # Non-empty: the scene painted the felt, the board, the seats and the chips.
    assert int((_pixels(image)[:, :, 3] > 0).sum()) > 0


def test_scene_render_is_deterministic_for_fixed_inputs(hand) -> None:
    prepared = _prepare(hand)
    # Same prepared inputs -> byte-identical frames: the scene holds no hidden clock,
    # randomness or widget state, which is what #1115's offscreen frames require.
    assert np.array_equal(_pixels(_render(prepared)), _pixels(_render(prepared)))
