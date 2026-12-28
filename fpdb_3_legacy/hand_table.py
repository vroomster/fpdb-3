"""A hand on a card table, one step at a time: beside the Hand Viewer's lists, and in the replayer.

The steps are those of the replayer (:func:`replay_render.build_replay_model`), so both
always tell the same story, and both draw it here: a table that reads at the width of a
pane as in a window of its own, with flat cards.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from itertools import combinations
from typing import Any

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QSizePolicy, QWidget

from fpdb_3_legacy.color_contrast import readable_on
from fpdb_3_legacy.i18n import gettext as _
from fpdb_3_legacy.localized_formats import format_currency
from fpdb_3_legacy.replay_down_cards import down_card_slots
from fpdb_3_legacy.replay_labels import action_label
from fpdb_3_legacy.ring_stats.styles import get_theme_palette

__all__ = ["POSITION_NAMES", "HandSteps", "HandTable", "card_strip", "draw_card", "hand_amount", "position_label"]

#: The size the table is designed at; a pane of another size scales it.
DESIGN = QSize(700, 430)
_RED, _BLACK, _FACE, _EDGE = "#c8202f", "#14181c", "#ffffff", "#c9ced4"
_BACK, _BACK_LINE = "#8f2f3a", "#c98a91"
#: From this many seats on, the name boxes are drawn smaller to stay apart.
CROWDED = 8


#: The positions as the hands store them, and as players call them.
POSITION_NAMES = {
    "S": "SB",
    "B": "BB",
    "0": "BTN",
    "1": "CO",
    "2": "HJ",
    "3": "LJ",
    "4": "MP",
    "5": "MP",
    "6": "UTG",
    "7": "UTG",
    "8": "Other",
    "9": "Unknown",
}


def position_label(position: Any) -> str:
    """A stored position as players call it."""
    return POSITION_NAMES.get(str(position), str(position))


def hand_amount(hand: Any, value: Any) -> str:
    """Money as the hand counts it: whole chips in a tournament, unless a pot was split into parts."""
    currency = str(hand.gametype.get("currency") or "USD")
    whole = hand.gametype.get("type") == "tour" and value == int(value)
    return format_currency(value, currency, 0 if whole else 2)


# -- cards ---------------------------------------------------------------------


def _suit_path(suit: str) -> QPainterPath:
    """A suit in a box one unit wide and high: drawn, since a font may lack it or color it."""
    path = QPainterPath()
    if suit == "d":
        path.moveTo(0.5, 0.0)
        for x, y in ((0.88, 0.5), (0.5, 1.0), (0.12, 0.5)):
            path.lineTo(x, y)
        path.closeSubpath()
        return path
    if suit == "h":
        path.moveTo(0.5, 0.98)
        path.cubicTo(0.1, 0.62, 0.0, 0.48, 0.0, 0.28)
        path.cubicTo(0.0, 0.02, 0.38, -0.06, 0.5, 0.24)
        path.cubicTo(0.62, -0.06, 1.0, 0.02, 1.0, 0.28)
        path.cubicTo(1.0, 0.48, 0.9, 0.62, 0.5, 0.98)
        return path
    path.setFillRule(Qt.FillRule.WindingFill)
    if suit == "s":
        path.moveTo(0.5, 0.0)
        path.cubicTo(0.9, 0.34, 1.0, 0.46, 1.0, 0.62)
        path.cubicTo(1.0, 0.86, 0.66, 0.9, 0.5, 0.68)
        path.cubicTo(0.34, 0.9, 0.0, 0.86, 0.0, 0.62)
        path.cubicTo(0.0, 0.46, 0.1, 0.34, 0.5, 0.0)
    else:
        path.addEllipse(QRectF(0.27, 0.0, 0.46, 0.46))
        path.addEllipse(QRectF(0.0, 0.36, 0.46, 0.46))
        path.addEllipse(QRectF(0.54, 0.36, 0.46, 0.46))
        path.addRect(QRectF(0.4, 0.36, 0.2, 0.3))
    path.moveTo(0.5, 0.6)
    path.lineTo(0.68, 1.0)
    path.lineTo(0.32, 1.0)
    path.closeSubpath()
    return path


def _known(card: str | None) -> bool:
    return bool(card) and len(str(card)) >= 2 and str(card)[-1] in "hdcs"  # noqa: PLR2004 - a rank and a suit


def draw_card(painter: QPainter, card: str | None, rect: QRectF, *, outline: QColor | None = None) -> None:
    """``Kh`` as a rank over its suit; anything unknown as a card's back."""
    painter.save()
    radius = rect.width() * 0.12
    known = _known(card)
    painter.setPen(QPen(QColor(_EDGE if known else _BACK_LINE), max(0.6, rect.width() * 0.02)))
    painter.setBrush(QColor(_FACE if known else _BACK))
    painter.drawRoundedRect(rect, radius, radius)
    if known:
        text = str(card)
        rank, suit = text[:-1].upper(), text[-1]
        color = QColor(_RED if suit in "hd" else _BLACK)
        font = QFont(painter.font())
        font.setPixelSize(max(6, round(rect.height() * 0.46)))
        font.setWeight(QFont.Weight.Bold)
        painter.setFont(font)
        painter.setPen(color)
        top = QRectF(rect.x(), rect.y() + rect.height() * 0.03, rect.width(), rect.height() * 0.52)
        painter.drawText(top, Qt.AlignmentFlag.AlignCenter, "10" if rank == "T" else rank)
        side = min(rect.height() * 0.32, rect.width() * 0.5)
        painter.translate(rect.center().x() - side / 2, rect.y() + rect.height() * 0.57)
        painter.scale(side, side)
        painter.fillPath(_suit_path(suit), color)
    else:
        inset = rect.width() * 0.14
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect.adjusted(inset, inset, -inset, -inset), radius / 2, radius / 2)
    painter.restore()
    if outline is not None:
        painter.save()
        painter.setPen(QPen(outline, max(1.5, rect.width() * 0.06)))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect, radius, radius)
        painter.restore()


def card_strip(cards: list[str], height: int, ratio: float, font: QFont) -> QPixmap:
    """A row of cards as a picture, for the headings of the streets."""
    width, gap = height * 0.72, 3
    pixmap = QPixmap(round((len(cards) * (width + gap)) * ratio), round(height * ratio))
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setFont(font)
    for index, card in enumerate(cards):
        draw_card(painter, card, QRectF(index * (width + gap) + 0.5, 0.5, width - 1, height - 1))
    painter.end()
    return pixmap


# -- the steps -----------------------------------------------------------------


@dataclass
class HandSteps:
    """A hand's steps, from the first cards dealt to its result."""

    hand: Any
    hero: str
    states: list[Any]
    #: The step each action of a street is made at, in the order of ``hand.actions[street]``.
    action_steps: dict[str, list[int]] = field(default_factory=dict)
    #: The step a street is dealt at.
    street_steps: dict[str, int] = field(default_factory=dict)

    @classmethod
    def of(cls, hand: Any, hero: str) -> HandSteps:
        from fpdb_3_legacy.replay_context import STEP_PHASE
        from fpdb_3_legacy.replay_render import build_replay_model

        model = build_replay_model(hand, info="", hero_name=hero)
        # The blinds are on the table when the hand opens: posting them is not a step to sit through.
        first = next(
            (n for n, step in enumerate(model.steps) if step.kind == STEP_PHASE and step.street != "BLINDSANTES"), 0
        )
        return cls.of_model(model, hero, first)

    @classmethod
    def of_model(cls, model: Any, hero: str, first: int = 0) -> HandSteps:
        """The steps of a replay already built, from its ``first`` one on."""
        from fpdb_3_legacy.replay_context import STEP_ACTION, STEP_PHASE

        steps = cls(model.hand, hero, model.states[first:])
        for index, step in enumerate(model.steps[first:]):
            if step.kind == STEP_PHASE and step.street:
                steps.street_steps.setdefault(step.street, index)
            elif step.kind == STEP_ACTION and step.action_street:
                steps.action_steps.setdefault(step.action_street, []).append(index)
        return steps

    @property
    def last(self) -> int:
        return len(self.states) - 1


def _runs(frame: Any) -> list[list[str]]:
    """The board on the table: one row, or one for each board of a hand run more than once."""
    boards = []
    for run in ("", "1", "2", "3"):
        cards: list[str] = []
        for street in (f"FLOP{run}", f"TURN{run}", f"RIVER{run}"):
            if street in frame.render_board:
                cards.extend(frame.board.get(street) or [])
        if cards:
            boards.append(cards)
    if frame.base == "stud" and "SEVENTH" in frame.render_board and frame.board.get("SEVENTH"):
        boards.append(list(frame.board["SEVENTH"]))
    if not boards and str(frame.category).startswith("cour") and frame.board.get("FLOP"):
        boards.append(list(frame.board["FLOP"][:1]))  # Courchevel shows its first card before the betting
    # The plain streets of a hand run twice repeat its first run.
    return boards[1:] if len(boards) > 1 and boards[0] == boards[1] else boards


# -- the table -----------------------------------------------------------------


class HandTable(QWidget):
    """The felt, the seats, the cards and the money of one step."""

    stepChanged = Signal(int)  # noqa: N815

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("handTable")
        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.steps: HandSteps | None = None
        self._positions: dict[str, str] = {}
        self._step = 0
        self._frame: Any = None
        self._money: Any = None
        #: How the replayer writes amounts, when they are in big blinds.
        self.amount_text: Callable[[Any], str] | None = None
        #: Keep the other players' cards face down until the hand is over.
        self.hide_others = False
        #: Room left around the seats, at the design's size, for the windows of a HUD.
        self.room = QPointF(0, 0)
        #: What lies over the table, in the widget's pixels: the bets are drawn clear of it.
        self.covered: Callable[[], list[QRectF]] = list

    # -- what is shown -----------------------------------------------------

    def set_steps(self, steps: HandSteps | None, position_name: Callable[[Any], str] = str) -> None:
        """Show the result of a hand; ``None`` clears the table."""
        self.steps = steps
        self._positions = {}
        if steps is not None:
            self._positions = {
                str(player[1]): position_name(steps.hand.get_player_position(player[1]))
                for player in steps.hand.players
            }
        self._show(steps.last if steps is not None else 0)

    @property
    def step(self) -> int:
        return self._step

    def go_to(self, step: int) -> None:
        """Show ``step``, kept within the hand."""
        if self.steps is None:
            return
        step = max(0, min(step, self.steps.last))
        if step != self._step:
            self._show(step)

    def _show(self, step: int) -> None:
        self._step, self._frame, self._money = step, None, None
        if self.steps is not None:
            from fpdb_3_legacy.replay_render import frame_from_state
            from fpdb_3_legacy.replayer_money import table_money

            state = self.steps.states[step]
            self._frame = frame_from_state(self.steps.hand, state)
            self._money = table_money(state)
        self.setAccessibleDescription(self.described())
        self.update()
        self.stepChanged.emit(step)

    def refresh(self) -> None:
        """Draw the step again, after a change to how it is shown."""
        self._show(self._step)

    def described(self) -> str:
        """The step in words, for a screen reader and the tests."""
        if self._frame is None:
            return ""
        parts = [" ".join(cards) for cards in _runs(self._frame)]
        parts.append(self._pot_text())
        parts.extend(f"{player.name}: {self._under_name(player)[0]}" for player in self._frame.players)
        return "\n".join(part for part in parts if part)

    # -- its size ----------------------------------------------------------

    def sizeHint(self) -> QSize:  # noqa: N802  # pylint: disable=invalid-name  # Qt override
        return QSize(520, self.heightForWidth(520))

    def minimumSizeHint(self) -> QSize:  # noqa: N802  # pylint: disable=invalid-name  # Qt override
        return QSize(280, self.heightForWidth(280))

    def hasHeightForWidth(self) -> bool:  # noqa: N802  # pylint: disable=invalid-name  # Qt override
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802  # pylint: disable=invalid-name  # Qt override
        return max(210, min(470, round(width * DESIGN.height() / DESIGN.width())))

    # -- its words ---------------------------------------------------------

    def _amount(self, value: Any) -> str:
        if self.amount_text is not None:
            return self.amount_text(value)
        return hand_amount(self.steps.hand, value)  # type: ignore[union-attr]

    def _pot_text(self) -> str:
        """The pot in the middle, with the bets still in front of the players counted in it."""
        if self._frame is None or self.steps is None:
            return ""
        if getattr(self.steps.states[self._step], "ended", False):
            total = getattr(self.steps.hand, "totalpot", None)
        else:
            total = sum((pot.amount for pot in self._money.pots), Decimal(0))
            total += sum((seat.amount for seat in self._money.seats if seat.kind == "bet"), Decimal(0))
        return _("Pot {amount}").format(amount=self._amount(total)) if total else ""

    def _under_name(self, player: Any) -> tuple[str, str]:
        """The line under a player's name, and whether it is ``acting``, ``out`` or plain."""
        state = self.steps.states[self._step].players[player.name]  # type: ignore[union-attr]
        position = self._positions.get(player.name, "")
        if player.action == "collected":
            return _("wins {amount}").format(amount=self._amount(player.chips)), "acting"
        if player.justacted and player.action and self._acts_now(player.name):
            return action_label(player.action), "acting"
        if state.folded:
            return ", ".join(part for part in (position, _("folded")) if part), "out"
        stack = _("all in") if player.allin and not player.stack else self._amount(player.stack)
        return ", ".join(part for part in (position, stack) if part), ""

    def _acts_now(self, name: str) -> bool:
        """Whether this step is ``name``'s action: the flag outlives it when a street opens."""
        steps = self.steps
        if steps is None or self._step == 0:
            return False
        for street, indexes in steps.action_steps.items():
            if self._step in indexes:
                return str(steps.hand.actions[street][indexes.index(self._step)][0]) == name
        return False

    def _cards_of(self, player: Any) -> list[str]:
        """The cards in front of a player at this step, backs for those never shown."""
        from fpdb_3_legacy.GuiReplayer import visible_hole_card_count

        state = self.steps.states[self._step]  # type: ignore[union-attr]
        is_hero = player.name == self.steps.hero  # type: ignore[union-attr]
        if state.players[player.name].folded and not is_hero:
            return []
        ended = bool(getattr(state, "ended", False))
        count = visible_hole_card_count(self._frame.category, self._frame.street, ended)
        cards = list(player.holecards[:count])
        if self.hide_others and not is_hero and not ended:
            # What a stud hand shows on the table was never hidden.
            down = down_card_slots("stud", self._frame.category) if self._frame.base == "stud" else range(len(cards))
            cards = ["0x" if index in down else card for index, card in enumerate(cards)]
        if is_hero:
            while cards and not _known(cards[-1]):
                cards.pop()
        elif not cards:
            cards = ["0x"] * count
        return cards

    # -- its drawing -------------------------------------------------------

    def paintEvent(self, _event: Any) -> None:  # noqa: N802  # pylint: disable=invalid-name  # Qt override
        if self._frame is None:
            return
        colors = get_theme_palette()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        scale, half = self._measure()
        painter.translate(self.width() / 2, self.height() / 2)
        painter.scale(scale, scale)
        self._draw_felt(painter, half, colors)
        self._draw_middle(painter, colors)
        self._draw_seats(painter, half, colors)
        painter.end()

    def _measure(self) -> tuple[float, QPointF]:
        """How much the design is scaled, and half the table's size at the design's scale.

        The scale leaves the pane's shape to the table: a wide pane gets a wide table.
        """
        across = (DESIGN.width() + 2 * self.room.x(), DESIGN.height() + 2 * self.room.y())
        scale = max(0.05, min(self.width() / across[0], self.height() / across[1]))
        return scale, QPointF(self.width() / 2 / scale - self.room.x(), self.height() / 2 / scale - self.room.y())

    def _places(self, half: QPointF) -> list[tuple[Any, QRectF, QRectF]]:
        """Each player clockwise from the hero, with their name box and the room of their cards."""
        from fpdb_3_legacy.GuiReplayer import order_players_clockwise, seat_anchors

        players = order_players_clockwise(self._frame.players, self.steps.hero)  # type: ignore[union-attr]
        box = QSize(104, 42) if len(players) >= CROWDED else QSize(122, 46)
        reach = QPointF(half.x() - box.width() / 2 - 4, half.y() - box.height() / 2 - 4)
        panels = []
        for anchor in seat_anchors(len(players)):
            panel = QRectF(0, 0, box.width(), box.height())
            panel.moveCenter(QPointF(anchor.x * reach.x(), anchor.y * reach.y()))
            panels.append(panel)
        areas = self._card_areas([self._cards_of(player) for player in players], panels, half)
        return list(zip(players, panels, areas, strict=True))

    def replay_layout(self) -> Any:
        """Where the table is drawn, in the widget's pixels, for the HUD that sits beside its seats.

        A seat keeps the room of its cards after a fold, so that a HUD stays where it is.
        """
        from fpdb_3_legacy.GuiReplayer import ReplayLayout, SeatLayout, full_hand_count

        scale, half = self._measure()
        middle = QPointF(self.width() / 2, self.height() / 2)

        def drawn(rect: QRectF) -> QRectF:
            return QRectF(middle + rect.topLeft() * scale, rect.size() * scale)

        places = self._places(half)
        panels = [panel for _player, panel, _area in places]
        dealt = [["0x"] * max(1, full_hand_count(self._frame.category)) for _place in places]
        seats = {
            player.name: SeatLayout(
                seat=player.seat,
                center=drawn(panel).center(),
                cards_rect=drawn(cards),
                panel_rect=drawn(panel),
                bet_rect=QRectF(),
                dealer_pos=drawn(panel).center(),
            )
            for (player, panel, _area), cards in zip(places, self._card_areas(dealt, panels, half), strict=True)
        }
        height = 44.0
        return ReplayLayout(
            table_rect=drawn(QRectF(-half.x(), -half.y(), 2 * half.x(), 2 * half.y())),
            board_rect=drawn(QRectF(-142, -58, 284, 110)),
            pot_rect=drawn(QRectF(-80, 18, 160, 32)),
            timeline_rect=QRectF(),
            card_width=round(height * 0.72 * scale),
            card_height=round(height * scale),
            card_spacing=height * 0.72 * scale,
            seats=seats,
        )

    @staticmethod
    def _font(painter: QPainter, pixels: float, *, bold: bool = False) -> QFont:
        font = QFont(painter.font())
        font.setPixelSize(round(pixels))
        font.setWeight(QFont.Weight.Bold if bold else QFont.Weight.Normal)
        return font

    @staticmethod
    def _draw_felt(painter: QPainter, half: QPointF, colors: Mapping[str, str]) -> None:
        rim = QRectF(-half.x() + 48, -half.y() + 28, 2 * half.x() - 96, 2 * half.y() - 56)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(colors["felt_rim"]))
        painter.drawEllipse(rim)
        painter.setBrush(QColor(colors["felt"]))
        painter.drawEllipse(rim.adjusted(13, 13, -13, -13))

    def _draw_middle(self, painter: QPainter, colors: Mapping[str, str]) -> None:
        """The board and the pot."""
        ink = QColor(readable_on("#f1f5ee", colors["felt"]))
        # A pot taken without showing a hand was not won by the cards on the board.
        winning = frozenset().union(
            *(p.winning_cards for p in self._frame.players if p.is_winner and any(map(_known, p.holecards)))
        )
        runs = _runs(self._frame)
        height = 72.0 if len(runs) < 2 else 96.0 / len(runs)  # noqa: PLR2004 - two boards share the room of one
        width, gap = height * 0.72, 6.0
        top = -56.0
        for cards in runs:
            left = -(len(cards) * (width + gap) - gap) / 2
            for index, card in enumerate(cards):
                rect = QRectF(left + index * (width + gap), top, width, height)
                outline = QColor(colors["accent"]) if card in winning and len(runs) == 1 else None
                draw_card(painter, card, rect, outline=outline)
            top += height + 4
        painter.setFont(self._font(painter, 19, bold=True))
        painter.setPen(ink)
        below = QRectF(-150, max(top, 20.0) if runs else -14, 300, 28)
        painter.drawText(below, Qt.AlignmentFlag.AlignCenter, self._pot_text())

    def _draw_seats(self, painter: QPainter, half: QPointF, colors: Mapping[str, str]) -> None:
        for player, panel, area in self._places(half):
            cards = self._draw_hole_cards(painter, player, panel, area, colors)
            self._draw_panel(painter, player, panel, colors)
            self._draw_money(painter, player, panel, cards, colors)

    @classmethod
    def _card_areas(cls, hands: list[list[str]], panels: list[QRectF], half: QPointF) -> list[QRectF]:
        """Where each hand lies: toward the middle, but clear of the hand of the next seat."""
        areas = [cls._card_area(cards, panel, half.x()) for cards, panel in zip(hands, panels, strict=True)]
        # From the top down: a hand moved off the seat above may then be on the seat below.
        for upper, lower in combinations(sorted(range(len(panels)), key=lambda seat: panels[seat].center().y()), 2):
            if areas[upper].intersects(areas[lower]):
                moved = cls._card_area(hands[lower], panels[lower], half.x(), outward=True)
                if moved.bottom() <= half.y():
                    areas[lower] = moved
        return areas

    @staticmethod
    def _card_area(cards: list[str], panel: QRectF, edge: float, *, outward: bool = False) -> QRectF:
        if not cards:
            return QRectF()
        # Side by side while they fit; a stud or draw hand is smaller, and spreads past its
        # seat, so that every rank stays readable.
        many = max(0, len(cards) - 4)
        height = (44.0 if panel.width() < 110 else 52.0) - 4 * min(many, 2)  # noqa: PLR2004 - the crowded seats
        width = height * 0.72
        pitch = min(width + 3, (panel.width() + 16 + 18 * many - width) / max(1, len(cards) - 1))
        spread = pitch * (len(cards) - 1) + width
        above = panel.center().y() > -height and not outward
        top = panel.top() - height - 3 if above else panel.bottom() + 3
        left = max(-edge + 2, min(panel.center().x() - spread / 2, edge - 2 - spread))
        return QRectF(left, top, spread, height)

    def _draw_hole_cards(
        self, painter: QPainter, player: Any, panel: QRectF, area: QRectF, colors: Mapping[str, str]
    ) -> QRectF:
        """The cards beside the name; the room they take, or the seat's without any."""
        cards = self._cards_of(player)
        if not cards:
            return panel
        width = area.height() * 0.72
        pitch = (area.width() - width) / max(1, len(cards) - 1)
        painter.save()
        if self.steps.states[self._step].players[player.name].folded:  # type: ignore[union-attr]
            painter.setOpacity(0.45)
        for index, card in enumerate(cards):
            outline = QColor(colors["accent"]) if player.is_winner and card in player.winning_cards else None
            draw_card(painter, card, QRectF(area.x() + index * pitch, area.y(), width, area.height()), outline=outline)
        painter.restore()
        return area

    def _draw_panel(self, painter: QPainter, player: Any, panel: QRectF, colors: Mapping[str, str]) -> None:
        text, tone = self._under_name(player)
        is_hero = player.name == self.steps.hero  # type: ignore[union-attr]
        ground = colors["sidebar_panel"]
        edge = colors["accent_indicator"] if is_hero or tone == "acting" else colors["border"]
        painter.setPen(QPen(QColor(edge), 2.0 if is_hero or tone == "acting" else 1.2))
        painter.setBrush(QColor(ground))
        painter.drawRoundedRect(panel, 8, 8)
        name_ink = colors["muted_text"] if tone == "out" else colors["window_text"]
        line_ink = colors["accent_text"] if tone == "acting" else colors["muted_text"]
        inner = panel.adjusted(6, 4, -6, -4)
        for line, ink, bold, align in (
            (player.name, name_ink, True, Qt.AlignmentFlag.AlignTop),
            (text, line_ink, False, Qt.AlignmentFlag.AlignBottom),
        ):
            font = self._font(painter, 14, bold=bold)
            painter.setFont(font)
            painter.setPen(QColor(readable_on(ink, ground)))
            shown = QFontMetricsF(font).elidedText(line, Qt.TextElideMode.ElideRight, inner.width())
            painter.drawText(inner, Qt.AlignmentFlag.AlignHCenter | align, shown)

    def _clear_of_cover(self, pill: QRectF) -> QRectF:
        """A bet moved toward the middle until no window of the HUD lies on it."""
        covered = self.covered()
        if not covered:
            return pill
        scale, _half = self._measure()
        middle = QPointF(self.width() / 2, self.height() / 2)
        taken = [QRectF((rect.topLeft() - middle) / scale, rect.size() / scale) for rect in covered]
        for step in range(13):
            moved = QRectF(pill)
            moved.moveCenter(pill.center() * (1 - step * 0.05))
            if not any(moved.intersects(rect) for rect in taken):
                return moved
        return pill

    def _draw_money(
        self, painter: QPainter, player: Any, panel: QRectF, cards: QRectF, colors: Mapping[str, str]
    ) -> None:
        """A bet, or a bet handed back, between the seat and the middle; and the dealer's button."""
        taken = panel.united(cards)
        above = panel.center().y() > 0
        # Beside the seat for the ends of the table, toward the middle for the others.
        if abs(panel.center().y()) < 60:  # noqa: PLR2004 - the two seats at the ends
            side = 1 if panel.center().x() < 0 else -1
            spot = QPointF((taken.right() + 40) if side > 0 else (taken.left() - 40), panel.center().y() + 4)
        else:
            y = taken.top() - 14 if above else taken.bottom() + 14
            spot = QPointF(panel.center().x() * 0.86, y)
        ended = bool(getattr(self.steps.states[self._step], "ended", False))  # type: ignore[union-attr]
        # The result is written on the winner's seat; a bet handed back then would read as one.
        amounts = [] if ended else [money.amount for money in self._money.in_front_of(player.name)]
        if amounts:
            text = self._amount(sum(amounts, Decimal(0)))
            font = self._font(painter, 14, bold=True)
            painter.setFont(font)
            width = QFontMetricsF(font).horizontalAdvance(text) + 30
            pill = self._clear_of_cover(QRectF(spot.x() - width / 2, spot.y() - 11, width, 22))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 110))
            painter.drawRoundedRect(pill, 11, 11)
            chip = QRectF(pill.left() + 4, pill.top() + 4, 14, 14)
            painter.setBrush(QColor("#f5c84b"))
            painter.drawEllipse(chip)
            painter.setPen(QPen(QColor("#8a6410"), 1.4, Qt.PenStyle.DotLine))
            painter.drawEllipse(chip.adjusted(2.5, 2.5, -2.5, -2.5))
            painter.setPen(QColor("#ffffff"))
            painter.drawText(pill.adjusted(20, 0, -6, 0), Qt.AlignmentFlag.AlignCenter, text)
        if str(player.seat) == str(getattr(self.steps.hand, "buttonpos", "")):  # type: ignore[union-attr]
            # Toward the middle, unless that is where the HUD puts its windows.
            inward = self.room.isNull()
            side = panel.right() if (panel.center().x() < 0) == inward else panel.left()
            disc = QRectF(side - 9, panel.center().y() - 9, 18, 18)
            painter.setPen(QPen(QColor("#9aa1a8"), 1))
            painter.setBrush(QColor("#ffffff"))
            painter.drawEllipse(disc)
            painter.setFont(self._font(painter, 11, bold=True))
            painter.setPen(QColor(_BLACK))
            painter.drawText(disc, Qt.AlignmentFlag.AlignCenter, "D")
