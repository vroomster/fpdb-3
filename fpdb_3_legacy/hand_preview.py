"""The selected hand, on a table and written out beside the Hand Viewer's list.

The list says when a hand was played and what it won. Seeing how it went meant opening
the replayer for each one; here the hand is on a table that plays it step by step, with
every action beside or below it, while the list stays in place. The replayer, with its
HUD and its figures, is one button away.
"""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from html import escape
from typing import Any

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from fpdb_3_legacy.hand_table import POSITION_NAMES, HandSteps, HandTable, card_strip, hand_amount
from fpdb_3_legacy.i18n import N_
from fpdb_3_legacy.i18n import gettext as _
from fpdb_3_legacy.localized_formats import format_utc_datetime
from fpdb_3_legacy.loggingFpdb import get_logger
from fpdb_3_legacy.ring_stats.styles import get_theme_palette

__all__ = ["HandPreview", "ListAndHand", "POSITION_NAMES", "action_lines", "known_cards", "street_title"]

log = get_logger("hand_preview")

WIDTH = 370
#: The width from which the actions have room beside the table rather than under it.
ACTIONS_BESIDE_TABLE = 800
ACTIONS_WIDTH = 270
#: How long a step stays on the table while the hand plays.
STEP_MS = 1000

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
    return [line[:3] for line in _numbered_lines(actions, hero)]


def _numbered_lines(actions: list[tuple[Any, ...]], hero: str | None) -> list[tuple[str, str, Any, int]]:
    """:func:`action_lines`, each with the index of the last action it tells."""
    lines: list[tuple[str, str, Any, int]] = []
    folded: list[str] = []

    def end_folds(before: int) -> None:
        if len(folded) == 1:
            lines.append((folded[0], _("folds"), None, before - 1))
        elif folded:
            lines.append((_("{n} players").format(n=len(folded)), _("fold"), None, before - 1))
        folded.clear()

    for index, action in enumerate(actions):
        player, kind = str(action[0]), str(action[1])
        if kind == "folds" and player != hero:
            folded.append(player)
            continue
        end_folds(index)
        words, field = _VERBS.get(kind, (kind, None))
        amount = action[field] if field is not None and len(action) > field else None
        text = _(words)
        if len(action) > 2 and action[-1] is True:  # noqa: PLR2004 - a fold has two fields, and no all-in
            text = _("{action}, all in").format(action=text)
        lines.append((player, text, amount, index))
    end_folds(len(actions))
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


class _ActionLine(QFrame):
    """One line of the hand; a click puts its step on the table."""

    clicked = Signal(int)

    def __init__(self, player: str, words: str, amount: str, *, is_hero: bool) -> None:
        super().__init__()
        self.setObjectName("actionLine")
        self.step: int | None = None
        muted = get_theme_palette()["muted_text"]
        row = QHBoxLayout(self)
        row.setContentsMargins(6, 2, 6, 2)
        row.setSpacing(8)
        name = f"<b>{escape(player)}</b>" if is_hero else escape(player)
        label = QLabel()
        label.setTextFormat(Qt.TextFormat.RichText)
        label.setText(f"{name}&nbsp; <span style='color:{muted}'>{escape(words)}</span>")
        row.addWidget(label, 1)
        if amount:
            row.addWidget(QLabel(amount))

    def set_step(self, step: int) -> None:
        self.step = step
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_current(self, current: bool) -> None:
        if bool(self.property("current")) != current:
            self.setProperty("current", current)
            self.style().unpolish(self)
            self.style().polish(self)

    def mouseReleaseEvent(self, event: Any) -> None:  # noqa: N802  # pylint: disable=invalid-name  # Qt override
        if self.step is not None and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.step)
        super().mouseReleaseEvent(event)


def _result(hand: Any, player: str) -> Any:
    """What the hand brought or cost ``player``, as the stored profit counts it.

    ``net_collected`` leaves out what went in with no bet: a pooled ante, and the splash
    money of the hands whose pot does not hold it.
    """
    pot = getattr(hand, "pot", None)
    net = hand.net_collected.get(player, 0) - (getattr(pot, "common", None) or {}).get(player, 0)
    splash = (getattr(hand, "splashWinnings", None) or {}).get(player, 0)
    if splash and not getattr(pot, "stp", 0):
        net += Decimal(str(splash))
    return net


class HandPreview(QFrame):
    """The pane beside the list: the hand's result, its table, its actions, and what to do with it."""

    replayRequested = Signal()  # noqa: N815
    reviewRequested = Signal()  # noqa: N815

    def __init__(self, draw_cards: Callable[[str], QPixmap], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("handPreview")
        self.setMinimumWidth(WIDTH)
        self._draw_cards = draw_cards
        self._hand: Any = None
        self._lines: list[_ActionLine] = []

        self._head = QWidget()
        self._head.setObjectName("handPreviewContent")
        self._head_layout = QVBoxLayout()
        self._head_layout.setSpacing(2)
        head = QHBoxLayout(self._head)
        head.setContentsMargins(20, 14, 14, 4)
        head.setSpacing(12)
        head.addLayout(self._head_layout, 1)

        self._content = QWidget()
        self._content.setObjectName("handPreviewContent")
        self._body = QVBoxLayout(self._content)
        self._body.setContentsMargins(14, 6, 14, 8)
        self._body.setSpacing(8)
        self._scroll = QScrollArea()
        self._scroll.setObjectName("handPreviewScroll")
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setWidget(self._content)

        self._middle = QBoxLayout(QBoxLayout.Direction.TopToBottom)
        self._middle.setSpacing(4)
        self._middle.addWidget(self._stage())
        self._middle.addWidget(self._scroll, 1)

        self.replay_button = QPushButton(_("Open in replayer"))
        self.replay_button.setObjectName("quietButton")
        self.replay_button.clicked.connect(lambda _checked=False: self.replayRequested.emit())
        self.review_button = QPushButton(_("Mark to review"))
        self.review_button.setObjectName("quietButton")
        self.review_button.clicked.connect(lambda _checked=False: self.reviewRequested.emit())
        self._buttons = QWidget()
        self._buttons.setObjectName("handPreviewContent")
        buttons = QHBoxLayout(self._buttons)
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(8)
        buttons.addWidget(self.replay_button)
        buttons.addWidget(self.review_button)
        head.addWidget(self._buttons, 0, Qt.AlignmentFlag.AlignTop)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(1, 1, 1, 1)
        outer.setSpacing(0)
        outer.addWidget(self._head)
        outer.addLayout(self._middle, 1)
        self.clear()

    def _stage(self) -> QWidget:
        """The table and the buttons that play the hand on it."""
        self.table = HandTable()
        self.table.stepChanged.connect(self._step_shown)
        self.back_button = QPushButton(_("Previous"))
        self.back_button.setToolTip(_("Previous action (Left arrow)"))
        self.back_button.clicked.connect(lambda _checked=False: self._move(-1))
        self.play_button = QPushButton(_("Play hand"))
        self.play_button.clicked.connect(lambda _checked=False: self.play(not self.playing))
        self.next_button = QPushButton(_("Next"))
        self.next_button.setToolTip(_("Next action (Right arrow)"))
        self.next_button.clicked.connect(lambda _checked=False: self._move(1))
        self.back_button.setObjectName("quietButton")
        self.next_button.setObjectName("quietButton")
        self.play_button.setObjectName("primaryButton")
        controls = QHBoxLayout()
        controls.setSpacing(8)
        controls.addStretch(1)
        for button in (self.back_button, self.play_button, self.next_button):
            button.setProperty("compact", True)
            controls.addWidget(button)
        controls.addStretch(1)
        for key, by in ((Qt.Key.Key_Left, -1), (Qt.Key.Key_Right, 1)):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(lambda by=by: self._move(by))
        self._timer = QTimer(self)
        self._timer.setInterval(STEP_MS)
        self._timer.timeout.connect(self._play_on)

        stage = QWidget()
        stage.setObjectName("handPreviewContent")
        layout = QVBoxLayout(stage)
        layout.setContentsMargins(8, 4, 8, 6)
        layout.setSpacing(8)
        layout.addWidget(self.table)
        layout.addLayout(controls)
        layout.addStretch(1)
        self._stage_widget = stage
        return stage

    def sizeHint(self) -> QSize:  # noqa: N802  # pylint: disable=invalid-name  # Qt override
        return QSize(WIDTH, 400)

    def resizeEvent(self, event: Any) -> None:  # noqa: N802  # pylint: disable=invalid-name  # Qt override
        """The actions go beside the table when both have room."""
        beside = event.size().width() >= ACTIONS_BESIDE_TABLE
        way = QBoxLayout.Direction.LeftToRight if beside else QBoxLayout.Direction.TopToBottom
        if self._middle.direction() != way:
            self._middle.setDirection(way)
            self._middle.setStretch(0, 1 if beside else 0)
            self._middle.setStretch(1, 0 if beside else 1)
            self._scroll.setMinimumWidth(ACTIONS_WIDTH if beside else 0)
            self._scroll.setMaximumWidth(ACTIONS_WIDTH if beside else 16_777_215)
        super().resizeEvent(event)

    def hideEvent(self, event: Any) -> None:  # noqa: N802  # pylint: disable=invalid-name  # Qt override
        self.play(False)
        super().hideEvent(event)

    # -- which hand ---------------------------------------------------------

    def clear(self) -> None:
        """Nothing is selected."""
        self._empty()
        hint = QLabel(_("Select a hand to see how it was played."))
        hint.setObjectName("mutedLabel")
        hint.setWordWrap(True)
        self._head_layout.addWidget(hint)
        self._stage_widget.hide()
        self._buttons.hide()

    def _empty(self) -> None:
        self.play(False)
        self._hand = None
        self.hand_id = None
        self._lines = []
        self.table.set_steps(None)
        _clear(self._head_layout)
        _clear(self._body)

    def show_hand(
        self,
        hand: Any,
        hero: str,
        position_name: Callable[[Any], str],
        *,
        to_review: bool = False,
        hand_id: int | None = None,
    ) -> None:
        """Show ``hand`` as ``hero`` played it: its result on the table, its actions beside.

        ``hand_id`` is its stored id, which the pane's buttons act on: the list's current
        row can move on without the selection the pane follows.
        """
        self._empty()
        self._hand = hand
        self.hand_id = hand_id
        steps = self._steps(hand, hero)
        self._title(hand, hero, steps)
        if steps is None:  # the cards are then only written out
            self._body.addLayout(self._players(hand, hero, position_name))
        for street in hand.actionStreets:
            cards = list(getattr(hand, "board", {}).get(street, []) or [])
            actions = [] if street == "BLINDSANTES" else hand.actions.get(street) or []
            if actions or cards:
                if self._body.count():
                    self._body.addWidget(self._rule())
                self._body.addLayout(self._street(street, cards, _numbered_lines(actions, hero), hero, steps))
        self._body.addStretch(1)
        for child in self._content.findChildren(QWidget):
            child.ensurePolished()  # its height comes from the theme's sheet
            if not child.testAttribute(Qt.WidgetAttribute.WA_WState_ExplicitShowHide):
                child.show()  # Qt shows it on the next turn, and a layout leaves out what is hidden
        self._body.invalidate()
        # Laid out now rather than on the next turn, or the lines are squeezed for one paint.
        for widget in (self._content, self._scroll):
            QApplication.sendEvent(widget, QEvent(QEvent.Type.LayoutRequest))
        self._scroll.verticalScrollBar().setValue(0)
        self._stage_widget.setVisible(steps is not None)
        self.table.set_steps(steps, position_name)
        self.set_to_review(to_review)
        self._buttons.show()

    @staticmethod
    def _steps(hand: Any, hero: str) -> HandSteps | None:
        try:
            return HandSteps.of(hand, hero)
        except Exception:  # noqa: BLE001 - a hand that cannot be stepped through can still be read
            log.exception("Could not put hand %s on the table", getattr(hand, "handid", "?"))
            return None

    def set_to_review(self, marked: bool) -> None:
        """Say whether the hand already waits for review."""
        self.review_button.setText(_("Marked to review") if marked else _("Mark to review"))
        self.review_button.setEnabled(not marked)

    # -- playing it ---------------------------------------------------------

    @property
    def playing(self) -> bool:
        return self._timer.isActive()

    def play(self, on: bool) -> None:
        """Play the hand from the step shown, or from its start once it has ended."""
        steps = self.table.steps
        if on and steps is not None:
            if self.table.step >= steps.last:
                self.table.go_to(0)
            self._timer.start()
        else:
            self._timer.stop()
        self.play_button.setText(_("Pause") if self.playing else _("Play hand"))

    def _play_on(self) -> None:
        self.table.go_to(self.table.step + 1)
        if self.table.steps is None or self.table.step >= self.table.steps.last:
            self.play(False)

    def _move(self, by: int) -> None:
        self.play(False)
        self.table.go_to(self.table.step + by)

    def _pick(self, step: int) -> None:
        self.play(False)
        self.table.go_to(step)

    def _step_shown(self, step: int) -> None:
        """Mark the action on the table, and keep it in sight."""
        steps = self.table.steps
        self.back_button.setEnabled(steps is not None and step > 0)
        self.next_button.setEnabled(steps is not None and step < steps.last)
        for line in self._lines:
            current = line.step == step
            line.set_current(current)
            if current:
                self._scroll.ensureWidgetVisible(line, 0, 40)

    # -- its words ----------------------------------------------------------

    def _title(self, hand: Any, hero: str, steps: HandSteps | None) -> None:
        if not getattr(hand, "net_collected", None):
            hand.calculate_net_collected()
        net = _result(hand, hero)
        folded = steps is not None and hero in steps.states[-1].players and steps.states[-1].players[hero].folded
        words = (
            _("Won {amount}") if net > 0 else _("Lost {amount}") if net < 0 else _("Folded") if folded else _("Even")
        )
        result = QLabel(words.format(amount=hand_amount(hand, abs(net))))
        result.setObjectName("handResult")
        palette = get_theme_palette()
        tone = "graph_up" if net > 0 else "graph_down" if net < 0 else "window_text"
        result.setStyleSheet(f"color: {palette[tone]};")
        self._head_layout.addWidget(result)
        about = [_("Hand {number}").format(number=hand.handid)]
        if played := getattr(hand, "startTime", None):
            about.append(format_utc_datetime(played))
        if table := getattr(hand, "tablename", ""):
            about.append(_("table {name}").format(name=table))
        number = QLabel(", ".join(about))
        number.setTextFormat(Qt.TextFormat.PlainText)
        number.setObjectName("mutedLabel")
        number.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        number.setWordWrap(True)
        self._head_layout.addWidget(number)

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
        self,
        street: str,
        cards: list[str],
        lines: list[tuple[str, str, Any, int]],
        hero: str,
        steps: HandSteps | None,
    ) -> QVBoxLayout:
        """A street's name, its cards and its actions, each a way to its step on the table."""
        column = QVBoxLayout()
        column.setSpacing(1)
        head = QHBoxLayout()
        head.setContentsMargins(6, 0, 6, 2)
        title = QLabel(street_title(street))
        title.setObjectName("sectionHeading")
        head.addWidget(title, 1)
        if cards:
            images = QLabel()
            images.setPixmap(card_strip(cards, 30, self.devicePixelRatioF(), self.font()))
            head.addWidget(images)
        column.addLayout(head)
        made_at = steps.action_steps.get(street, []) if steps is not None else []
        for player, words, amount, index in lines:
            written = "" if amount is None else hand_amount(self._hand, amount)
            line = _ActionLine(player, words, written, is_hero=player == hero)
            if index < len(made_at):
                line.set_step(made_at[index])
                line.clicked.connect(self._pick)
            self._lines.append(line)
            column.addWidget(line)
        return column

    @staticmethod
    def _rule() -> QFrame:
        rule = QFrame()
        rule.setObjectName("hairline")
        rule.setFixedHeight(1)
        return rule


class ListAndHand(QSplitter):
    """The list and the pane, sharing the width by what the list needs until the user drags the bar."""

    def __init__(self, table: QWidget, pane: HandPreview) -> None:
        super().__init__(Qt.Orientation.Horizontal)
        self.setObjectName("handsAndPreview")
        self._list = table
        self.addWidget(table)
        self.addWidget(pane)
        self.setStretchFactor(0, 1)
        self.setStretchFactor(1, 1)
        self.setCollapsible(0, False)
        self._dragged = False
        self.splitterMoved.connect(self._moved)

    def _moved(self, *_args: int) -> None:
        self._dragged = True

    def resizeEvent(self, event: Any) -> None:  # noqa: N802  # pylint: disable=invalid-name  # Qt override
        super().resizeEvent(event)
        if not self._dragged:
            self.share()

    def share(self) -> None:
        """Give the list its columns, up to a little more than half; the rest is the table's."""
        if self._dragged or self.width() < 2 * WIDTH:
            return
        header = getattr(self._list, "horizontalHeader", None)
        needed = header().length() + 24 if header is not None and header().length() else self.width()
        width = min(needed, round(self.width() * 0.54))
        self.setSizes([width, self.width() - width])
