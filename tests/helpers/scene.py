"""One frame of a hand as the shared images draw it, with what the painter placed.

The replayer's window draws its own card table; :class:`ReplayScenePainter` draws the
images a hand is shared as. This keeps the painter of the last frame, so that a test can
read its amounts, chips and dealer button.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import patch

from fpdb_3_legacy import replay_render
from fpdb_3_legacy.replay_scene import ReplayScenePainter

GRAPHICS = Path(__file__).resolve().parents[2] / "gfx"


def paint_scene(
    hand: Any, index: int, size: tuple[int, int], *, hero: str | None = None, big_blind: Decimal | None = None
) -> ReplayScenePainter:
    """Draw step ``index`` of ``hand`` at ``size``, and return the painter that did."""
    painters: list[ReplayScenePainter] = []

    class Kept(ReplayScenePainter):
        """The painter itself, remembered."""

        def __init__(self, options: Any) -> None:
            super().__init__(options)
            painters.append(self)

    options = replay_render.RenderOptions(
        logical_width=size[0],
        logical_height=size[1],
        hero_name=hero,
        big_blind=big_blind,
        graphics_path=str(GRAPHICS),
        skin_from_env=False,
    )
    with patch.object(replay_render, "ReplayScenePainter", Kept):
        replay_render.render_frame_image(hand, index, options)
    (painter,) = painters
    return painter
