"""widgets.py

Widgets graphiques réutilisables pour les vues statistiques de FPDB :
- KpiCard : Carte KPI avec titre, valeur et jauge de progression
- StyleBar : Part des mains relancées, suivies et jetées avant le flop
- PlainTable : Petit tableau en lecture seule, sans défilement
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import QFrame, QHeaderView, QLabel, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget

from fpdb_3_legacy.cell_colors import install_cell_colors, set_tone
from fpdb_3_legacy.i18n import gettext as _
from fpdb_3_legacy.localized_formats import format_number
from fpdb_3_legacy.ring_stats.styles import get_theme_palette


class KpiCard(QFrame):
    """Carte statistique au style moderne pour afficher des métriques clés."""

    def __init__(self, title: str, value: str, trend: str = "", value_type: str = "normal", parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("kpiCard")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 20, 0)
        layout.setSpacing(2)

        # Titre de la stat
        self.title_label = QLabel(title)
        self.title_label.setObjectName("kpiTitle")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignLeft)

        # Valeur principale
        self.value_label = QLabel(value)
        if value_type == "green":
            self.value_label.setObjectName("kpiValueGreen")
        elif value_type == "red":
            self.value_label.setObjectName("kpiValueRed")
        else:
            self.value_label.setObjectName("kpiValue")
        self.value_label.setAlignment(Qt.AlignmentFlag.AlignLeft)

        layout.addWidget(self.title_label)
        layout.addWidget(self.value_label)

        # Tendance optionnelle (ex: +3% ou flèche)
        if trend:
            self.trend_label = QLabel(trend)
            c = get_theme_palette()
            self.trend_label.setStyleSheet(f"font-size: 10px; font-weight: bold; color: {c.get('muted_text', '#a0aec0')};")
            layout.addWidget(self.trend_label)

    def set_value(self, value: str, value_type: str = "normal") -> None:
        """Met à jour la valeur affichée et adapte son style CSS."""
        self.value_label.setText(value)
        if value_type == "green":
            self.value_label.setObjectName("kpiValueGreen")
        elif value_type == "red":
            self.value_label.setObjectName("kpiValueRed")
        else:
            self.value_label.setObjectName("kpiValue")
        # Forcer le rafraîchissement de la feuille de style
        self.value_label.style().unpolish(self.value_label)
        self.value_label.style().polish(self.value_label)


class StyleBar(QWidget):
    """How a player enters pots: the shares of hands raised, called and given no money."""

    _BAR_HEIGHT = 10

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._shares = (0.0, 0.0, 0.0)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, self._BAR_HEIGHT + 8, 0, 0)
        self.text = QLabel()
        self.text.setObjectName("styleBarText")
        self.text.setTextFormat(Qt.TextFormat.RichText)
        self.text.setWordWrap(True)
        layout.addWidget(self.text)

    def set_values(self, vpip: float, pfr: float) -> None:
        """Split 100% into raises (PFR), calls (the rest of VPIP) and the hands with no money put in.

        The last are folds, and the big blind's checks.
        """
        raised = max(0.0, min(100.0, pfr))
        played = max(raised, min(100.0, vpip))
        self._shares = (raised, played - raised, 100.0 - played)
        self.refresh_theme()

    def _colours(self) -> tuple[str, str, str]:
        palette = get_theme_palette()
        return (
            palette.get("accent", "#319795"),
            palette.get("graph_ev", "#f59e3d"),
            palette.get("border", "#4a5568"),
        )

    def refresh_theme(self, _colors=None, _theme_colors=None) -> None:
        """Redraw the bar and its key in the current theme's colours."""
        labels = (_("Raises"), _("Calls"), _("Folds and checks"))
        self.text.setText(
            "&nbsp;&nbsp; ".join(
                f"<span style='color:{colour}'>&#9632;</span> {label}&nbsp;{format_number(share, 0)}%"
                for label, share, colour in zip(labels, self._shares, self._colours(), strict=True)
            ),
        )
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        outline = QPainterPath()
        outline.addRoundedRect(QRectF(0, 0, self.width(), self._BAR_HEIGHT), 3, 3)
        painter.setClipPath(outline)
        left = 0.0
        for share, colour in zip(self._shares, self._colours(), strict=True):
            width = self.width() * share / 100.0
            painter.fillRect(QRectF(left, 0, width, self._BAR_HEIGHT), QColor(colour))
            left += width


class PlainTable(QTableWidget):
    """A short read-only list that shows every row, for a summary beside a chart."""

    _ROW_HEIGHT = 30

    def __init__(self, headings: list[str], parent=None) -> None:
        super().__init__(0, len(headings), parent)
        self.setObjectName("plainTable")
        self.setHorizontalHeaderLabels(headings)
        self.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setShowGrid(False)
        install_cell_colors(self)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(self._ROW_HEIGHT)
        header = self.horizontalHeader()
        header.setHighlightSections(False)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for column in range(len(headings)):
            heading = self.horizontalHeaderItem(column)
            if heading is not None:
                heading.setTextAlignment(self._alignment(column))
        self.set_rows([])

    @staticmethod
    def _alignment(column: int) -> Qt.AlignmentFlag:
        side = Qt.AlignmentFlag.AlignRight if column else Qt.AlignmentFlag.AlignLeft
        return side | Qt.AlignmentFlag.AlignVCenter

    def set_rows(self, rows: list[list[tuple[str, str]]]) -> None:
        """Fill the table with ``(text, tone)`` cells; the tone is green, red or normal."""
        self.setRowCount(len(rows))
        for row, cells in enumerate(rows):
            for column, (text, tone) in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setTextAlignment(self._alignment(column))
                set_tone(item, {"green": 1, "red": -1}.get(tone, 0))
                self.setItem(row, column, item)
        self.setFixedHeight(self.horizontalHeader().sizeHint().height() + len(rows) * self._ROW_HEIGHT + 2)
