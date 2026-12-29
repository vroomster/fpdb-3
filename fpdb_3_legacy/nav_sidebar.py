"""The screens of fpdb, listed down the left side of the main window.

The nine menus named everything fpdb can do and left the player to find the six screens
they open every day among them. Those screens are here, in one column that is always on
show, with the one being read marked. Everything else is still in the menus, which open
from the button at the bottom.

The list is data, like ``menu_layout``: an entry names the method of the main window that
opens its screen and the tab that screen opens as.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from fpdb_3_legacy.i18n import N_
from fpdb_3_legacy.i18n import gettext as _

__all__ = ["NAVIGATION", "NavEntry", "NavGroup", "NavSidebar", "base_tab_name", "entry_for_tab"]

WIDTH = 200


@dataclass(frozen=True)
class NavEntry:
    """One screen: its label, the main window's method that opens it, and its tab's name."""

    label: str
    handler: str
    tab: str


@dataclass(frozen=True)
class NavGroup:
    title: str
    entries: tuple[NavEntry, ...]


NAVIGATION: tuple[NavGroup, ...] = (
    NavGroup(
        N_("Cash"),
        (
            NavEntry(N_("Player stats"), "tab_ring_player_stats", "Ring Player Stats"),
            NavEntry(N_("Graphs"), "tabGraphViewer", "Graphs"),
            NavEntry(N_("Hands"), "tab_hand_viewer", "Hand Viewer"),
            NavEntry(N_("Sessions"), "tab_session_stats", "Session Stats"),
            NavEntry(N_("Calendar"), "tab_results_viewer", "Results Calendar"),
            NavEntry(N_("Opponents"), "tab_opponents_report", "Opponents Report"),
        ),
    ),
    NavGroup(
        N_("Study"),
        (
            NavEntry(N_("Study explorer"), "tab_study_explorer", "Study Explorer"),
            NavEntry(N_("Research"), "tab_research_browser", "Research Browser"),
        ),
    ),
    NavGroup(
        N_("Tournaments"),
        (
            NavEntry(N_("Results"), "tab_tourney_player_stats", "Tourney Stats"),
            NavEntry(N_("Graphs"), "tabTourneyGraphViewer", "Tourney Graphs"),
            NavEntry(N_("Hands"), "tab_tourney_viewer_stats", "Tourney Viewer"),
        ),
    ),
    NavGroup(
        N_("Import"),
        (
            NavEntry(N_("Bulk import"), "tab_bulk_import", "Bulk Import"),
            NavEntry(N_("Auto import"), "tab_auto_import", "Auto Import"),
        ),
    ),
    NavGroup(N_("HUD"), (NavEntry(N_("Live HUD"), "tab_hud", "HUD"),)),
)


#: The groups whose screens only show what is stored.
REPORT_GROUPS = ("Cash", "Tournaments")


def base_tab_name(tab: str) -> str:
    """The name a tab was opened under: ``Graphs (2)`` is a second ``Graphs``."""
    return re.sub(r" \(\d+\)$", "", tab)


def entry_for_tab(tab: str) -> NavEntry | None:
    """The entry whose screen ``tab`` is, or None for a screen the sidebar does not list."""
    wanted = base_tab_name(tab)
    for group in NAVIGATION:
        for entry in group.entries:
            if wanted in (entry.tab, _(entry.tab)):
                return entry
    return None


def report_for_tab(tab: str) -> NavEntry | None:
    """The entry of a report opened from the sidebar, which can be closed and opened again.

    None for a second copy of a report, which holds hands of its own, for the study
    screens, which hold unsaved work, and for the import and HUD screens, which may be running.
    """
    entry = entry_for_tab(tab)
    if entry is None or tab != base_tab_name(tab):
        return None
    reports = (group for group in NAVIGATION if group.title in REPORT_GROUPS)
    return entry if any(entry in group.entries for group in reports) else None


class NavSidebar(QFrame):
    """The column of screens. It asks for one; the main window opens or shows it."""

    entryRequested = Signal(object)  # noqa: N815  # a NavEntry
    menuRequested = Signal()  # noqa: N815

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("navSidebar")
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self._buttons: dict[NavEntry, QPushButton] = {}

        column = QWidget()
        column.setObjectName("navColumn")
        layout = QVBoxLayout(column)
        layout.setContentsMargins(12, 20, 12, 12)
        layout.setSpacing(2)
        name = QLabel("FPDB")
        name.setObjectName("navTitle")
        layout.addWidget(name)
        for group in NAVIGATION:
            heading = QLabel(_(group.title))
            heading.setObjectName("navHeading")
            layout.addWidget(heading)
            for entry in group.entries:
                layout.addWidget(self._entry_button(entry, _(group.title)))
        layout.addStretch(1)

        scroll = QScrollArea()
        scroll.setObjectName("navScroll")
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(column)

        self.menu_button = self._button(_("Settings and more"), "navEntry", self.menuRequested.emit)
        self.menu_button.setToolTip(_("Every menu: preferences, database, tools, look and help"))
        foot = QWidget()
        foot.setObjectName("navFoot")
        foot_layout = QVBoxLayout(foot)
        foot_layout.setContentsMargins(12, 8, 12, 12)
        foot_layout.addWidget(self.menu_button)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(scroll, 1)
        outer.addWidget(foot)
        # Wide enough for its longest entry in any language and at any text size.
        self.setFixedWidth(max(WIDTH, column.sizeHint().width() + scroll.verticalScrollBar().sizeHint().width()))

    def _button(self, text: str, name: str, callback: Callable[[], object]) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName(name)
        button.setFlat(True)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda _checked=False: callback())
        return button

    def _entry_button(self, entry: NavEntry, group: str) -> QPushButton:
        button = self._button(_(entry.label), "navEntry", lambda: self.entryRequested.emit(entry))
        button.setProperty("current", False)
        button.setAccessibleName(f"{group}: {_(entry.label)}")  # two groups have a Graphs and a Hands
        self._buttons[entry] = button
        return button

    def button(self, entry: NavEntry) -> QPushButton:
        return self._buttons[entry]

    def set_current(self, entry: NavEntry | None) -> None:
        """Mark the screen on show; none when it is one the sidebar does not list."""
        for candidate, button in self._buttons.items():
            current = candidate is entry
            if button.property("current") != current:
                button.setProperty("current", current)
                button.style().unpolish(button)
                button.style().polish(button)
