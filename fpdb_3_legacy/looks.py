"""The three color sets of the Graphite layout, and the question that offers them once.

fpdb has one layout. What a player chooses is its colors: Graphite, the green of a card
room, or the light Ledger set. They are asked the first time this version starts, before
the main window is built, and the same three lead View > Themes afterwards.

Each look is an ordinary theme file in ``themes/``, so everything that follows a theme
(the HUD process, the popups, the graphs) follows a look with nothing of its own.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from fpdb_3_legacy.i18n import N_
from fpdb_3_legacy.i18n import gettext as _
from fpdb_3_legacy.loggingFpdb import get_logger

__all__ = [
    "DEFAULT_LOOK",
    "LOOKS",
    "Look",
    "LookCards",
    "LookChooser",
    "ask_for_look",
    "look_name",
    "needs_look_choice",
]

log = get_logger("looks")


@dataclass(frozen=True)
class Look:
    """One color set: its theme file, its name, and what it is like."""

    theme: str
    name: str
    description: str


LOOKS: tuple[Look, ...] = (
    Look("graphite.xml", N_("Graphite"), N_("Dark gray with a blue accent")),
    Look("graphite_felt.xml", N_("Card room"), N_("Dark green felt with gold")),
    Look("graphite_ledger.xml", N_("Ledger"), N_("Light, like a printed page")),
)
DEFAULT_LOOK = LOOKS[0].theme


def look_name(theme: str) -> str | None:
    """The name of the look whose theme file is ``theme``; None for any other theme."""
    return next((_(look.name) for look in LOOKS if look.theme == theme), None)


def needs_look_choice(config: Any) -> bool:
    """True until the player has chosen a look once, on a new installation or an old one."""
    chosen = getattr(config, "is_look_chosen", None)
    return callable(chosen) and not chosen()


class _LookCard(QAbstractButton):
    """A small drawing of the layout in one look's own colors, and its name under it."""

    activated = Signal()

    def __init__(self, look: Look, colors: dict[str, str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.look = look
        self._colors = colors
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(_(look.name))
        self.setAccessibleDescription(_(look.description))

    def sizeHint(self) -> QSize:  # noqa: N802  # pylint: disable=invalid-name  # Qt override
        return QSize(250, 178 + 2 * self.fontMetrics().height() + 14)

    def minimumSizeHint(self) -> QSize:  # noqa: N802  # pylint: disable=invalid-name  # Qt override
        return self.sizeHint()

    def mouseDoubleClickEvent(self, _event) -> None:  # noqa: N802  # pylint: disable=invalid-name  # Qt override
        self.setChecked(True)
        self.activated.emit()

    def _color(self, role: str) -> QColor:
        return QColor(self._colors.get(role, "#808080"))

    def paintEvent(self, _event) -> None:  # noqa: N802  # pylint: disable=invalid-name  # Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(3, 3, self.width() - 6, 168)
        shape = QPainterPath()
        shape.addRoundedRect(box, 8, 8)
        painter.save()
        painter.setClipPath(shape)
        painter.fillRect(box, self._color("base"))
        self._paint_navigation(painter, box)
        self._paint_report(painter, QRectF(box.left() + 70, box.top() + 16, box.width() - 86, box.height() - 30))
        painter.restore()
        self._paint_ring(painter, shape)
        self._paint_name(painter, box.bottom() + 10)
        painter.end()

    def _paint_navigation(self, painter: QPainter, box: QRectF) -> None:
        painter.fillRect(QRectF(box.left(), box.top(), 56, box.height()), self._color("sidebar"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._color("selection"))
        painter.drawRoundedRect(QRectF(box.left() + 6, box.top() + 14, 44, 14), 3, 3)
        for row in range(6):
            painter.setBrush(self._color("primaryTextColor" if row == 0 else "muted_text"))
            painter.drawRoundedRect(QRectF(box.left() + 12, box.top() + 19 + row * 18, 30 - (row % 3) * 5, 4), 2, 2)
        painter.fillRect(QRectF(box.left() + 56, box.top(), 1, box.height()), self._color("border"))

    def _paint_report(self, painter: QPainter, area: QRectF) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._color("graph_up"))
        painter.drawRoundedRect(QRectF(area.left(), area.top(), 46, 12), 3, 3)
        for column in range(3):
            painter.setBrush(self._color("primaryTextColor"))
            painter.drawRoundedRect(QRectF(area.left() + 62 + column * 34, area.top() + 4, 22, 6), 2, 2)
        curve = area.adjusted(0, 28, 0, -34)
        for line in range(3):
            y = curve.top() + line * curve.height() / 2
            painter.fillRect(QRectF(curve.left(), y, curve.width(), 1), self._color("grid"))
        points = (0.75, 0.6, 0.68, 0.4, 0.5, 0.3, 0.45, 0.2, 0.28, 0.05)
        path = QPainterPath()
        for index, value in enumerate(points):
            x = curve.left() + index * curve.width() / (len(points) - 1)
            y = curve.top() + value * curve.height()
            if index:
                path.lineTo(x, y)
            else:
                path.moveTo(x, y)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(self._color("primaryColor"), 2))
        painter.drawPath(path)
        painter.setPen(Qt.PenStyle.NoPen)
        for row in range(2):
            y = area.bottom() - 18 + row * 14
            painter.setBrush(self._color("muted_text"))
            painter.drawRoundedRect(QRectF(area.left(), y, 54, 4), 2, 2)
            painter.setBrush(self._color("graph_down" if row else "graph_up"))
            painter.drawRoundedRect(QRectF(area.right() - 26, y, 26, 4), 2, 2)

    def _paint_ring(self, painter: QPainter, shape: QPainterPath) -> None:
        painter.setBrush(Qt.BrushStyle.NoBrush)
        accent = self.palette().color(self.foregroundRole())
        faint = QColor(accent)
        faint.setAlpha(70)
        chosen = self.isChecked()
        painter.setPen(QPen(accent if chosen else faint, 3 if chosen else 1))
        painter.drawPath(shape)

    def _paint_name(self, painter: QPainter, top: float) -> None:
        ink = self.palette().color(self.foregroundRole())
        height = self.fontMetrics().height()
        font = self.font()
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(ink)
        painter.drawText(QRectF(4, top, self.width() - 8, height), Qt.AlignmentFlag.AlignLeft, _(self.look.name))
        painter.setFont(self.font())
        painter.drawText(
            QRectF(4, top + height + 2, self.width() - 8, height), Qt.AlignmentFlag.AlignLeft, _(self.look.description)
        )


class LookCards(QWidget):
    """The looks as cards in a row, one of them chosen."""

    lookPicked = Signal(str)  # noqa: N815
    activated = Signal()

    def __init__(self, current: str = DEFAULT_LOOK, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.cards: dict[str, _LookCard] = {}
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(18)
        for look in LOOKS:
            card = _LookCard(look, _theme_file_colors(look.theme), self)
            card.activated.connect(self.activated)
            self.group.addButton(card)
            self.cards[look.theme] = card
            row.addWidget(card)
        chosen = self.cards.get(current, self.cards[DEFAULT_LOOK])
        chosen.setChecked(True)
        self.setFocusProxy(chosen)
        self.group.buttonClicked.connect(lambda card: self.lookPicked.emit(card.look.theme))

    @property
    def theme(self) -> str:
        """The theme file of the look chosen now."""
        card = self.group.checkedButton()
        return card.look.theme if isinstance(card, _LookCard) else DEFAULT_LOOK


class LookChooser(QDialog):
    """Three cards, one of them chosen, and Continue."""

    lookPicked = Signal(str)  # noqa: N815

    def __init__(self, current: str = DEFAULT_LOOK, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(_("Choose a look"))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(18)
        title = QLabel(_("Choose a look"))
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        hint = QLabel(
            _(
                "The screens are the same in all three. You can change this later under Settings and more > View > Themes."
            )
        )
        hint.setObjectName("mutedLabel")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.look_cards = LookCards(current)
        self.look_cards.activated.connect(self.accept)
        self.look_cards.lookPicked.connect(self.lookPicked)
        self.cards = self.look_cards.cards
        layout.addWidget(self.look_cards)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.continue_button = QPushButton(_("Continue"))
        self.continue_button.setObjectName("primaryButton")
        self.continue_button.setDefault(True)
        self.continue_button.clicked.connect(self.accept)
        buttons.addWidget(self.continue_button)
        layout.addLayout(buttons)
        self.look_cards.setFocus()

    @property
    def theme(self) -> str:
        """The theme file of the look chosen now."""
        return self.look_cards.theme

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802  # pylint: disable=invalid-name  # Qt override
        """Return continues from a card too, where a focused button would otherwise keep the key."""
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.accept()
            return
        super().keyPressEvent(event)


def _theme_file_colors(theme: str) -> dict[str, str]:
    """Every color ``theme`` names, for drawing a look that is not the one on screen."""
    from defusedxml import ElementTree

    from fpdb_3_legacy.ThemeManager import BUNDLED_THEMES_DIR

    try:
        root = ElementTree.fromstring((BUNDLED_THEMES_DIR / theme).read_text(encoding="utf-8"))
    except (OSError, ElementTree.ParseError):
        log.exception("Could not read the colors of %s", theme)
        return {}
    return {str(color.get("name")): (color.text or "").strip() for color in root.iter("color")}


def ask_for_look(config: Any, theme_manager: Any) -> bool:
    """Ask for a look if it has never been chosen, and show and save it. True if one was chosen.

    Picking a card shows its colors at once, on the question itself. Closing the question
    without continuing keeps the theme that was there, and it is asked again next time.
    """
    if not needs_look_choice(config):
        return False
    before = theme_manager.get_qt_material_theme()
    start = before if before in {look.theme for look in LOOKS} else DEFAULT_LOOK
    theme_manager.set_qt_material_theme(start, save=False)
    dialog = LookChooser(start)
    dialog.lookPicked.connect(lambda theme: theme_manager.set_qt_material_theme(theme, save=False))
    if dialog.exec() != QDialog.DialogCode.Accepted:
        theme_manager.set_qt_material_theme(before, save=False)
        return False
    theme_manager.set_qt_material_theme(dialog.theme, save=True)
    try:
        config.set_look_chosen()
    except OSError:
        log.exception("Could not save that a look was chosen")
    return True
