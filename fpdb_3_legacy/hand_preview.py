"""The selected hand, written out beside the Hand Viewer's list.

The list says when a hand was played and what it won. Reading how it went meant opening
the replayer for each one; here the cards, the board and every action are on show while
the list stays in place, and the replayer is one button away.
"""

from __future__ import annotations

from collections.abc import Callable
from html import escape
from typing import Any

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from fpdb_3_legacy.i18n import N_
from fpdb_3_legacy.i18n import gettext as _
from fpdb_3_legacy.localized_formats import format_currency
from fpdb_3_legacy.ring_stats.styles import get_theme_palette

__all__ = ["HandPreview", "action_lines", "known_cards", "street_title"]

WIDTH = 330

_STREETS = {
    "PREFLOP": N_("Preflop"),
    "FLOP": N_("Flop"),
    "TURN": N_("Turn"),
    "RIVER": N_("River"),
    "SECOND": N_("Second street"),
    "THIRD": N_("Third street"),
    "FOURTH": N_("Fourth street"),
    "FIFTH": N_("Fifth street"),
    "SIXTH": N_("Sixth street"),
    "SEVENTH": N_("Seventh street"),
    "DEAL": N_("Before the draw"),
    "DRAWONE": N_("First draw"),
    "DRAWTWO": N_("Second draw"),
    "DRAWTHREE": N_("Third draw"),
}

#: Each action as the hand holds it: its wording, and which of its fields is the amount.
#: A raise is (player, "raises", by, to, called, all-in) and is read by what it goes to.
_VERBS: dict[str, tuple[str, int | None]] = {
    "folds": (N_("folds"), None),
    "checks": (N_("checks"), None),
    "calls": (N_("calls"), 2),
    "bets": (N_("bets"), 2),
    "raises": (N_("raises to"), 3),
    "completes": (N_("completes to"), 3),
    "bringin": (N_("brings in"), 2),
    "stands pat": (N_("stands pat"), None),
    "discards": (N_("discards"), None),
    "cashout": (N_("cashes out"), None),
}


def street_title(street: str) -> str:
    """``FLOP`` as a reader knows it; ``FLOP2`` is the second run of it."""
    base = street.rstrip("123")
    name = _(_STREETS[base]) if base in _STREETS else street.capitalize()
    run = street[len(base) :]
    return _("{street}, run {run}").format(street=name, run=run) if run else name


def action_lines(actions: list[tuple[Any, ...]], hero: str | None) -> list[tuple[str, str, Any]]:
    """One ``(player, words, amount)`` per action; opponents' folds in a row share a line."""
    lines: list[tuple[str, str, Any]] = []
    folded: list[str] = []

    def end_folds() -> None:
        if len(folded) == 1:
            lines.append((folded[0], _("folds"), None))
        elif folded:
            lines.append((_("{n} players").format(n=len(folded)), _("fold"), None))
        folded.clear()

    for action in actions:
        player, kind = str(action[0]), str(action[1])
        if kind == "folds" and player != hero:
            folded.append(player)
            continue
        end_folds()
        words, field = _VERBS.get(kind, (kind, None))
        amount = action[field] if field is not None and len(action) > field else None
        text = _(words)
        if len(action) > 2 and action[-1] is True:  # noqa: PLR2004 - a fold has two fields, and no all-in
            text = _("{action}, all in").format(action=text)
        lines.append((player, text, amount))
    end_folds()
    return lines


def known_cards(hand: Any, player: str) -> list[str]:
    """The cards of ``player`` that the hand history shows, or none."""
    if hand.gametype.get("base") == "draw":
        # The hand after the last draw that shows one.
        for street in reversed(hand.holeStreets):
            if player in hand.holecards[street]:
                cards = [*hand.holecards[street][player][1], *hand.holecards[street][player][0]]
                if any(card != "0x" for card in cards):
                    return cards
        return []
    cards = hand.join_holecards(player, asList=True)
    return list(cards) if any(card != "0x" for card in cards) else []


def _clear(layout: Any) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item.widget() is not None:
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout() is not None:
            _clear(item.layout())
            item.layout().deleteLater()


class HandPreview(QFrame):
    """The pane beside the list. It shows a hand and asks for the two things done with one."""

    replayRequested = Signal()  # noqa: N815
    reviewRequested = Signal()  # noqa: N815

    def __init__(self, draw_cards: Callable[[str], QPixmap], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("handPreview")
        self.setMinimumWidth(WIDTH)
        self._draw_cards = draw_cards
        self._hand: Any = None

        self._content = QWidget()
        self._content.setObjectName("handPreviewContent")
        self._body = QVBoxLayout(self._content)
        self._body.setContentsMargins(20, 18, 20, 12)
        self._body.setSpacing(12)
        scroll = QScrollArea()
        scroll.setObjectName("handPreviewScroll")
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(self._content)

        self.replay_button = QPushButton(_("Open in replayer"))
        self.replay_button.setObjectName("quietButton")
        self.replay_button.clicked.connect(lambda _checked=False: self.replayRequested.emit())
        self.review_button = QPushButton(_("Mark to review"))
        self.review_button.setObjectName("quietButton")
        self.review_button.clicked.connect(lambda _checked=False: self.reviewRequested.emit())
        self._buttons = QWidget()
        self._buttons.setObjectName("handPreviewContent")
        buttons = QHBoxLayout(self._buttons)
        buttons.setContentsMargins(20, 8, 20, 16)
        buttons.setSpacing(8)
        buttons.addWidget(self.replay_button)
        buttons.addWidget(self.review_button)
        buttons.addStretch(1)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(1, 1, 1, 1)
        outer.setSpacing(0)
        outer.addWidget(scroll, 1)
        outer.addWidget(self._buttons)
        self.clear()

    def sizeHint(self) -> QSize:  # noqa: N802  # pylint: disable=invalid-name  # Qt override
        return QSize(WIDTH, 400)

    def clear(self) -> None:
        """Nothing is selected."""
        self._hand = None
        _clear(self._body)
        hint = QLabel(_("Select a hand to see how it was played."))
        hint.setObjectName("mutedLabel")
        hint.setWordWrap(True)
        self._body.addWidget(hint)
        self._body.addStretch(1)
        self._buttons.hide()

    def show_hand(self, hand: Any, hero: str, position_name: Callable[[Any], str], *, to_review: bool = False) -> None:
        """Write out ``hand`` as ``hero`` played it."""
        self._hand = hand
        _clear(self._body)
        currency = str(hand.gametype.get("currency") or "USD")
        self._body.addLayout(self._title(hand, hero, currency))
        self._body.addLayout(self._players(hand, hero, position_name))
        for street in hand.actionStreets:
            cards = list(getattr(hand, "board", {}).get(street, []) or [])
            actions = [] if street == "BLINDSANTES" else hand.actions.get(street) or []
            if actions or cards:
                self._body.addWidget(self._rule())
                self._body.addLayout(self._street(street, cards, action_lines(actions, hero), hero, currency))
        self._body.addStretch(1)
        self.set_to_review(to_review)
        self._buttons.show()

    def set_to_review(self, marked: bool) -> None:
        """Say whether the hand already waits for review."""
        self.review_button.setText(_("Marked to review") if marked else _("Mark to review"))
        self.review_button.setEnabled(not marked)

    def _title(self, hand: Any, hero: str, currency: str) -> QHBoxLayout:
        row = QHBoxLayout()
        number = QLabel(_("Hand {number}").format(number=hand.handid))
        number.setObjectName("sectionHeading")
        number.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row.addWidget(number, 1)
        if not getattr(hand, "net_collected", None):
            hand.calculate_net_collected()
        net = hand.net_collected.get(hero, 0)
        result = QLabel(format_currency(net, currency, show_plus=True))
        result.setObjectName("handResult")
        palette = get_theme_palette()
        tone = "graph_up" if net > 0 else "graph_down" if net < 0 else "muted_text"
        result.setStyleSheet(f"color: {palette[tone]};")
        row.addWidget(result)
        return row

    def _players(self, hand: Any, hero: str, position_name: Callable[[Any], str]) -> QGridLayout:
        """The hero's cards, and those of the opponents who showed theirs."""
        shown = [player[1] for player in hand.players if player[1] != hero]
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(5)
        place = 0
        for name in (hero, *shown):
            cards = known_cards(hand, name)
            if not cards and name != hero:
                continue
            position = position_name(hand.get_player_position(name))
            label = QLabel(f"{name}, {position}")
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setObjectName("mutedLabel")
            images = QLabel()
            images.setPixmap(self._draw_cards(" ".join(cards)))
            wide = len(cards) > 2  # noqa: PLR2004 - two cards sit side by side with another player's
            row, column = (place, 0) if wide else (place // 2 * 2, place % 2)
            grid.addWidget(label, row, column, 1, 2 if wide else 1)
            grid.addWidget(images, row + 1, column, 1, 2 if wide else 1)
            place += 2 if wide else 1
        grid.setColumnStretch(1, 1)
        return grid

    def _street(
        self, street: str, cards: list[str], lines: list[tuple[str, str, Any]], hero: str, currency: str
    ) -> QGridLayout:
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(4)
        head = QHBoxLayout()
        head.setSpacing(10)
        title = QLabel(street_title(street))
        title.setObjectName("mutedLabel")
        head.addWidget(title)
        if cards:
            images = QLabel()
            pixmap = self._draw_cards(" ".join(cards))
            images.setPixmap(pixmap.scaledToHeight(30, Qt.TransformationMode.SmoothTransformation))
            head.addWidget(images)
        head.addStretch(1)
        grid.addLayout(head, 0, 0, 1, 2)
        muted = get_theme_palette()["muted_text"]
        for row, (player, words, amount) in enumerate(lines, start=1):
            name = f"<b>{escape(player)}</b>" if player == hero else escape(player)
            label = QLabel()
            label.setTextFormat(Qt.TextFormat.RichText)
            label.setText(f"{name}&nbsp; <span style='color:{muted}'>{escape(words)}</span>")
            grid.addWidget(label, row, 0)
            if amount is not None:
                value = QLabel(format_currency(amount, currency))
                value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                grid.addWidget(value, row, 1)
        grid.setColumnStretch(0, 1)
        return grid

    @staticmethod
    def _rule() -> QFrame:
        rule = QFrame()
        rule.setObjectName("hairline")
        rule.setFixedHeight(1)
        return rule
