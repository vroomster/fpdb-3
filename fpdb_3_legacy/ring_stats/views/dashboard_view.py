"""dashboard_view.py

The first tab of the player statistics: a strip of key numbers, the profit curve,
the results by position, the preflop style and the latest sessions.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QBoxLayout, QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from fpdb_3_legacy.active_filter_bar import FlowLayout
from fpdb_3_legacy.i18n import gettext as _
from fpdb_3_legacy.localized_formats import format_currency, format_number, format_utc_datetime
from fpdb_3_legacy.plot_performance import enable_large_curve_rendering
from fpdb_3_legacy.ring_stats.money import format_by_currency, net_totals, tone
from fpdb_3_legacy.ring_stats.styles import get_theme_palette
from fpdb_3_legacy.ring_stats.views.widgets import KpiCard, PlainTable, StyleBar

if TYPE_CHECKING:
    from fpdb_3_legacy.session_analytics import SessionMetrics

#: Seats in the order they act before the flop, as a table names them.
POSITION_ORDER = ("UTG", "UTG+1", "MP", "MP+1", "HJ", "CO", "Btn", "SB", "BB")
#: The list is a reminder of the last days, not the Sessions screen.
RECENT_SESSIONS = 5


#: The width from which the seats' table has room for its figures beside the curve.
SEATS_BESIDE_CURVE = 860


class ProfitGraphWidget(pg.PlotWidget):
    """Widget pyqtgraph performant pour le graphique de profit cumulé."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.showGrid(x=False, y=True, alpha=0.3)
        self.setObjectName("profitCurve")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.getPlotItem().setContentsMargins(0, 4, 8, 6)
        enable_large_curve_rendering(self)
        self.update_style()

    def sizeHint(self) -> QSize:  # noqa: N802  # pylint: disable=invalid-name  # Qt override
        """What it needs, not Qt's 640 by 480: the sessions under it stay on the screen."""
        return QSize(480, 240)

    def update_style(self) -> None:
        """Adapte les couleurs au thème courant de l'application."""
        c = get_theme_palette()
        bg_color = c.get("window", "#1a202c")
        text_color = c.get("text", "#edf2f7")
        grid_color = c.get("grid", "#4a5568")

        self.setBackground(bg_color)
        self.setLabel("bottom", _("Hands played"), **{"color": text_color, "font-size": "8pt"})
        axis_pen = pg.mkPen(color=grid_color, width=1)
        self.getAxis("left").setPen(axis_pen)
        self.getAxis("bottom").setPen(axis_pen)
        self.getAxis("left").setTextPen(pg.mkPen(color=text_color))
        self.getAxis("bottom").setTextPen(pg.mkPen(color=text_color))

    def plot_profit_data(self, profits: tuple[np.ndarray, ...] | list[float], hands: list[int]) -> None:
        """Trace les courbes de profit cumulé, dont le net hors splash."""
        self.clear()
        self.update_style()

        if not profits:
            return

        c = get_theme_palette()
        color_down = c.get("graph_nonshowdown", "#f56565")
        border_color = c.get("border", "#4a5568")

        if isinstance(profits, tuple) and len(profits) in (4, 5):
            green, blue, red, ev = profits[:4]
            nosplash = profits[4] if len(profits) == 5 else np.array([])
        else:
            green = np.cumsum(profits)
            blue = np.array([])
            red = np.array([])
            ev = np.array([])
            nosplash = np.array([])

        if len(green) == 0:
            return

        x = np.arange(len(green))

        # Ligne zéro
        self.addLine(y=0, pen=pg.mkPen(color=border_color, width=1, style=Qt.PenStyle.DashLine))

        # 1. Net Profit
        self.plot(x, green, pen=pg.mkPen(color=c.get("accent", "#48bb78"), width=2), name="Net Profit").setZValue(10)

        # 2. Showdown Profit
        if len(blue) > 0:
            self.plot(x, blue, pen=pg.mkPen(color=c.get("graph_showdown", "#3182ce"), width=1), name="Showdown")

        # 3. Non-Showdown Profit
        if len(red) > 0:
            self.plot(x, red, pen=pg.mkPen(color=color_down, width=1), name="Non-Showdown")

        # 4. All-In EV
        if len(ev) > 0 and not np.all(ev == 0):
            self.plot(x, ev, pen=pg.mkPen(color=c.get("graph_ev", "#dd6b20"), width=1), name="All-In EV")

        if len(nosplash) > 0 and not np.array_equal(nosplash, green):
            self.plot(x, nosplash, pen=pg.mkPen(color=c.get("graph_no_splash", "#ed8936"), width=1), name="Net profit excluding splash")


    def key(self) -> str:
        """The drawn curves and their colours, as a line of rich text above the plot."""
        c = get_theme_palette()
        curves = {
            "Net Profit": (_("Net"), c.get("accent", "#48bb78")),
            "Showdown": (_("Showdown"), c.get("graph_showdown", "#3182ce")),
            "Non-Showdown": (_("Non-showdown"), c.get("graph_nonshowdown", "#f56565")),
            "All-In EV": (_("All-in EV"), c.get("graph_ev", "#dd6b20")),
            "Net profit excluding splash": (_("Net excluding splash"), c.get("graph_no_splash", "#ed8936")),
        }
        drawn = [curves[item.name()] for item in self.listDataItems() if item.name() in curves]
        return "&nbsp;&nbsp; ".join(
            f"<span style='color:{colour}'>&#9644;</span>&nbsp;{label.replace(' ', '&nbsp;')}" for label, colour in drawn
        )


def _heading(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("sectionHeading")
    return label


def _percent(value: float | None) -> str:
    return "–" if value is None else f"{format_number(value, 1)}%"


def _signed(value: float | None) -> tuple[str, str]:
    """A win rate with its sign, and the tone it is written in."""
    if value is None:
        return "–", "normal"
    rounded = round(value, 1)
    if not rounded:
        return format_number(0, 1), "normal"
    return ("+" if rounded > 0 else "") + format_number(rounded, 1), "green" if rounded > 0 else "red"


def _length(seconds: int) -> str:
    hours, minutes = divmod(round(seconds / 60), 60)
    if hours:
        return _("{hours} h {minutes:02d} min").format(hours=hours, minutes=minutes)
    return _("{minutes} min").format(minutes=minutes)


class DashboardTab(QScrollArea):
    """Onglet Dashboard principal."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("dashboard")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self._profits: Any = []
        self._positions: dict[str, dict] = {}
        self._sessions: list[SessionMetrics] = []

        page = QWidget()
        page.setObjectName("dashboardPage")
        self.setWidget(page)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(18)

        layout.addLayout(self._key_numbers())
        middle = self._middle = QHBoxLayout()
        middle.setSpacing(24)
        middle.addLayout(self._curve(), 3)
        middle.addLayout(self._seats_and_style(), 2)
        layout.addLayout(middle, 1)
        layout.addWidget(self._recent_sessions())

    def resizeEvent(self, event) -> None:  # noqa: N802  # pylint: disable=invalid-name  # Qt override
        """Put the seats under the curve when there is no room for them beside it."""
        beside = event.size().width() >= SEATS_BESIDE_CURVE
        way = QBoxLayout.Direction.LeftToRight if beside else QBoxLayout.Direction.TopToBottom
        if self._middle.direction() != way:
            self._middle.setDirection(way)
        super().resizeEvent(event)

    def _key_numbers(self) -> QHBoxLayout:
        """The net result first and larger, the rest beside it."""
        self.card_net = KpiCard(_("Net result"), "0.00")
        self.card_net.setProperty("lead", True)
        self.card_hands = KpiCard(_("Hands"), "0")
        self.card_bb100 = KpiCard("bb/100", "–")
        self.card_vpip = KpiCard("VPIP", "–")
        self.card_pfr = KpiCard("PFR", "–")
        self.card_3bet = KpiCard("3-bet", "–")
        self.card_agg = KpiCard(_("Aggression"), "–")
        self.card_cbet = KpiCard("C-bet", "–")
        self.card_wtsd = KpiCard(_("Went to showdown"), "–")
        self.card_wmsd = KpiCard(_("Won at showdown"), "–")
        for card, meaning in (
            (self.card_bb100, _("Big blinds won for every 100 hands")),
            (self.card_vpip, _("How often you put money in the pot by choice before the flop")),
            (self.card_pfr, _("How often you raise before the flop")),
            (self.card_3bet, _("How often you raise again after someone else raised before the flop")),
            (self.card_agg, _("Bets and raises for every call after the flop")),
            (self.card_cbet, _("How often you bet again after raising the street before")),
            (self.card_wtsd, _("How often you reach showdown after seeing a flop")),
            (self.card_wmsd, _("How often you win at showdown")),
        ):
            card.setToolTip(meaning)
        strip = QHBoxLayout()
        strip.setSpacing(16)
        strip.addWidget(self.card_net, 0, Qt.AlignmentFlag.AlignTop)
        numbers = QWidget()
        numbers.setObjectName("dashboardNumbers")
        flow = FlowLayout(numbers, spacing=8)
        for card in (
            self.card_hands,
            self.card_bb100,
            self.card_vpip,
            self.card_pfr,
            self.card_3bet,
            self.card_agg,
            self.card_cbet,
            self.card_wtsd,
            self.card_wmsd,
        ):
            flow.addWidget(card)
        strip.addWidget(numbers, 1)
        return strip

    def _curve(self) -> QVBoxLayout:
        """The profit curve, under the key to its lines."""
        curve = QVBoxLayout()
        curve.setSpacing(6)
        curve_head = QHBoxLayout()
        curve_head.addWidget(_heading(_("Profit over time")))
        curve_head.addStretch(1)
        self.curve_key = QLabel()
        self.curve_key.setObjectName("mutedLabel")
        self.curve_key.setTextFormat(Qt.TextFormat.RichText)
        curve_head.addWidget(self.curve_key)
        curve.addLayout(curve_head)
        self.canvas = ProfitGraphWidget(self)
        self.canvas.setMinimumHeight(220)
        curve.addWidget(self.canvas, 1)
        return curve

    def _seats_and_style(self) -> QVBoxLayout:
        """The results by seat, and how pots are entered."""
        side = QVBoxLayout()
        side.setSpacing(6)
        side.addWidget(_heading(_("By position")))
        self.positions_table = PlainTable([_("Seat"), _("Hands"), "VPIP", "PFR", "bb/100"])
        side.addWidget(self.positions_table)
        side.addSpacing(12)
        side.addWidget(_heading(_("Before the flop")))
        self.style_bar = StyleBar()
        side.addWidget(self.style_bar)
        side.addStretch(1)
        return side

    def _recent_sessions(self) -> QWidget:
        self.sessions_section = QWidget()
        recent = QVBoxLayout(self.sessions_section)
        recent.setContentsMargins(0, 0, 0, 0)
        recent.setSpacing(6)
        recent.addWidget(_heading(_("Recent sessions")))
        self.sessions_table = PlainTable([_("Started"), _("Length"), _("Hands"), _("Net"), "bb/100"])
        recent.addWidget(self.sessions_table)
        self.sessions_section.hide()  # until there are sessions to list
        return self.sessions_section

    def update_data(self, summary_stats: dict, profits: list[float]) -> None:
        """Fill the key numbers and draw the profit curve."""
        self._profits = profits
        self.card_hands.set_value(format_number(summary_stats.get("hands", 0), 0))

        # One amount per currency: dollars and euros are never added together.
        totals = net_totals(summary_stats)
        self.card_net.set_value(format_by_currency(totals), value_type=tone(totals))
        self.card_net.setToolTip(
            _("Results in several currencies are shown side by side, never added together.") if len(totals) > 1 else "",
        )

        bb100, bb100_tone = _signed(summary_stats.get("bb100"))
        self.card_bb100.set_value(bb100, value_type=bb100_tone)
        self.card_vpip.set_value(_percent(summary_stats.get("vpip")))
        self.card_pfr.set_value(_percent(summary_stats.get("pfr")))
        self.card_3bet.set_value(_percent(summary_stats.get("pf3")))
        aggression = summary_stats.get("aggfac")
        self.card_agg.set_value("–" if aggression is None else format_number(aggression, 2))
        self.card_cbet.set_value(_percent(summary_stats.get("cbet")))
        self.card_wtsd.set_value(_percent(summary_stats.get("wtsd")))
        self.card_wmsd.set_value(_percent(summary_stats.get("wmsd")))

        self.style_bar.set_values(summary_stats.get("vpip") or 0.0, summary_stats.get("pfr") or 0.0)
        self.style_bar.setVisible(bool(summary_stats))
        self.canvas.plot_profit_data(profits, list(range(len(profits))))
        self.curve_key.setText(self.canvas.key())

    def update_positions(self, positions: dict[str, dict]) -> None:
        """List the results by seat, keyed by the names in ``POSITION_ORDER``."""
        self._positions = positions
        rows = []
        for seat in POSITION_ORDER:
            stats = positions.get(seat)
            if not stats:
                continue
            rows.append(
                [
                    (_("Button") if seat == "Btn" else seat, "normal"),
                    (format_number(stats.get("n", 0), 0), "normal"),
                    (_percent(stats.get("vpip")), "normal"),
                    (_percent(stats.get("pfr")), "normal"),
                    _signed(stats.get("bb100")),
                ],
            )
        self.positions_table.set_rows(rows)

    def update_sessions(self, sessions: list[SessionMetrics]) -> None:
        """List the latest of ``sessions``, given oldest first, with the last one on top."""
        self._sessions = sessions[-RECENT_SESSIONS:]
        rows = []
        for session in reversed(self._sessions):
            net = {session.currency: session.profit_minor / 100}
            started = datetime.fromtimestamp(session.start_timestamp, tz=UTC)
            rows.append(
                [
                    (format_utc_datetime(started), "normal"),
                    (_length(session.end_timestamp - session.start_timestamp), "normal"),
                    (format_number(session.hands, 0), "normal"),
                    (format_currency(net[session.currency], session.currency, show_plus=True), tone(net)),
                    _signed(session.bb_per_100),
                ],
            )
        self.sessions_table.set_rows(rows)
        self.sessions_section.setVisible(bool(rows))

    def refresh_theme(self, colors=None, theme_colors=None) -> None:
        """Redraw what is painted from the palette after a change of theme."""
        self.canvas.plot_profit_data(self._profits, [])
        self.curve_key.setText(self.canvas.key())
        self.style_bar.refresh_theme()
        self.update_positions(self._positions)
        self.update_sessions(self._sessions)
