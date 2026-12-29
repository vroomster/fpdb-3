"""The setup a new player is taken through once, before the main window is built.

Three steps: the look, the poker rooms (name at the tables and hand history folder, found
by fpdb where it can), and what to do first. Configure > Setup Guide opens the last two
again. Nothing is written until the end, and leaving the guide counts as an answer: it is
not opened by itself a second time.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from fpdb_3_legacy import config_xml as cx
from fpdb_3_legacy.DetectInstalledSites import DetectInstalledSites, network_for_site
from fpdb_3_legacy.disabled_sites import is_site_disabled
from fpdb_3_legacy.i18n import gettext as _
from fpdb_3_legacy.loggingFpdb import get_logger
from fpdb_3_legacy.looks import DEFAULT_LOOK, LOOKS, LookCards, needs_look_choice

__all__ = ["Room", "SetupGuide", "apply_setup", "find_rooms", "needs_setup", "room_label", "run_first_setup"]

log = get_logger("first_run_setup")

#: What the shipped configuration has where a player's own name goes. "Hero" is a
#: player's name only in a room that is turned on: the template has it in rooms that are off.
_PLACEHOLDER = "YOUR SCREEN NAME HERE"
_NO_NAME = frozenset({"", _PLACEHOLDER, "YOUR_SCREEN_NAME"})
_TEMPLATE_NAMES = _NO_NAME | {"Hero"}

#: Rooms the configuration calls by their network's or an older name.
_ROOM_LABELS = {
    "WinningPoker": "ACR Poker / Americas Cardroom",
    "PacificPoker": "888poker",
    "SealsWithClubs": "SwC Poker",
}


@dataclass(frozen=True)
class Room:
    """One poker room as the player set it up."""

    site: str
    screen_name: str = ""
    hh_path: str = ""
    ts_path: str = ""


def room_label(site: str) -> str:
    """The name players know the room by."""
    return _ROOM_LABELS.get(site, site)


def _is_set_up(site: Any) -> bool:
    return site.screen_name not in (_NO_NAME if site.enabled else _TEMPLATE_NAMES)


def _is_untouched(site: Any) -> bool:
    """Whether a room is as the template has it: nobody's, even where the template turns it on."""
    return not _is_set_up(site) and (not site.enabled or not site.HH_path or _PLACEHOLDER in site.HH_path)


def _can_be_read(config: Any, site: str) -> bool:
    """Whether fpdb has a converter for the room's hands; the template lists rooms it has none for."""
    return not is_site_disabled(site) and config.get_site_hhc(site) is not None


def needs_setup(config: Any) -> bool:
    """True for a new player: no room has their name, and they have not been through the guide."""
    return not config.is_setup_done() and not any(_is_set_up(site) for site in config.supported_sites.values())


def find_rooms(config: Any) -> list[Room]:
    """The rooms installed on this computer that the configuration knows, each once."""
    detector = DetectInstalledSites(config=config)
    by_name = {site.replace(".", "").lower(): site for site in config.supported_sites}
    found: dict[str, Room] = {}

    def add(site: str | None, result: dict[str, Any]) -> None:
        if site is None or site in found or not _can_be_read(config, site):
            return
        found[site] = Room(site, result["heroname"] or "", result["hhpath"], result.get("tspath") or "")

    for results, key, network_site in (
        (detector.get_all_pokerstars_variants(), "variant", "PokerStars"),
        (detector.get_all_ipoker_skins(), "skin", "iPoker"),
        (detector.get_all_partypoker_skins(), "skin", "PartyPoker"),
    ):
        # A skin the configuration has no entry for is read by its network's own.
        fallback = network_site if network_site in config.supported_sites else None
        for result in results:
            if result.get("hhpath"):
                name = str(result.get(key, network_site))
                add(by_name.get(name.replace(".", "").lower(), fallback), result)
    networks: dict[str, list[str]] = {}
    for site in config.supported_sites:
        if _can_be_read(config, site):
            networks.setdefault(network_for_site(site), []).append(site)
    for network, sites in networks.items():
        info = detector.get_site_info(network)
        if network in ("PokerStars", "iPoker", "PartyGaming") or not info or not info["detected"]:
            continue
        # One installation is one room, also where the settings know it by several names
        # (ACR): the one the player uses, else the one named like it.
        used = [site for site in sites if _is_set_up(config.supported_sites[site])]
        named = [site for site in sites if site == info.get("skin")]
        add((used or named or sites)[0], info)
    return list(found.values())


def _same_folder(one: str, other: str) -> bool:
    return bool(one and other) and os.path.normcase(os.path.normpath(one)) == os.path.normcase(os.path.normpath(other))


class _RoomRow(QFrame):
    """One room: whether to use it, the player's name there, and its hand history folder."""

    def __init__(self, room: Room, *, saved: bool = False, parent: QWidget | None = None) -> None:
        """``saved``: the room comes from the settings, not from this guide."""
        super().__init__(parent)
        self.site = room.site
        self._before = room
        self._saved = saved
        grid = QGridLayout(self)
        grid.setContentsMargins(12, 8, 12, 12)
        grid.setColumnStretch(1, 1)
        label = room_label(room.site)
        self.use = QCheckBox(label)
        self.use.setChecked(True)
        grid.addWidget(self.use, 0, 0, 1, 3)
        self.name = QLineEdit(room.screen_name)
        self.name.setPlaceholderText(_("Your name at the tables"))
        self.name.setAccessibleName(_("Screen name on {room}").format(room=label))
        grid.addWidget(QLabel(_("Screen name")), 1, 0)
        grid.addWidget(self.name, 1, 1, 1, 2)
        self.folder = QLineEdit(room.hh_path)
        self.folder.setPlaceholderText(_("The folder where the room saves your hands"))
        self.folder.setAccessibleName(_("Hand history folder of {room}").format(room=label))
        self.browse = QPushButton(_("Browse…"))
        self.browse.setAutoDefault(False)
        self.browse.clicked.connect(self._browse)
        grid.addWidget(QLabel(_("Hand history folder")), 2, 0)
        grid.addWidget(self.folder, 2, 1)
        grid.addWidget(self.browse, 2, 2)
        for widget in (self.name, self.folder, self.browse):
            self.use.toggled.connect(widget.setEnabled)

    def _browse(self) -> None:
        start = self.folder.text() if os.path.isdir(self.folder.text()) else os.path.expanduser("~")
        folder = QFileDialog.getExistingDirectory(
            self, _("Hand history folder of {room}").format(room=room_label(self.site)), start
        )
        if folder:
            self.folder.setText(folder)

    def problem(self) -> str | None:
        """What is missing from a room to be used, in words for the player."""
        label = room_label(self.site)
        if not self.name.text().strip():
            return _("Enter your screen name on {room}, or untick the room.").format(room=label)
        folder = self.folder.text().strip()
        if not folder:
            return _("Choose the hand history folder of {room}, or untick the room.").format(room=label)
        if not os.path.isdir(os.path.expanduser(folder)):
            return _("The hand history folder of {room} does not exist. Choose another, or untick the room.").format(
                room=label
            )
        return None

    def room(self) -> Room:
        """The room as it is filled in now."""
        folder = os.path.expanduser(self.folder.text().strip())
        before = self._before
        own_summaries = self._saved and before.ts_path and not _same_folder(before.ts_path, before.hh_path)
        if own_summaries or (self._saved and _same_folder(folder, before.hh_path)):
            summaries = before.ts_path  # the player's setting, which this guide does not show
        elif _same_folder(folder, before.hh_path):
            summaries = before.ts_path or folder
        else:
            summaries = folder  # what was found belongs to the folder found
        return Room(self.site, self.name.text().strip(), folder, summaries)


class SetupGuide(QDialog):
    """The steps, one at a time, with Back and Next."""

    def __init__(self, config: Any, theme_manager: Any = None, parent: QWidget | None = None) -> None:
        """With ``theme_manager`` the first step is the look; without it the guide starts at the rooms."""
        super().__init__(parent)
        self.config = config
        self.cards: LookCards | None = None
        self.rows: dict[str, _RoomRow] = {}
        self._search_started = self._search_done = False
        self.setWindowTitle(_("Set up FPDB"))
        self.resize(880, 600)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)
        self.step_label = QLabel()
        self.step_label.setObjectName("mutedLabel")
        layout.addWidget(self.step_label)
        self.pages = QStackedWidget()
        layout.addWidget(self.pages, 1)
        if theme_manager is not None:
            self.pages.addWidget(self._look_page(theme_manager))
        self.rooms_page = self._rooms_page()
        self.pages.addWidget(self.rooms_page)
        self.pages.addWidget(self._start_page())
        layout.addLayout(self._buttons())
        for site in config.supported_sites.values():
            # One turned off is shown too, unticked: a search that finds it must not turn it on.
            if not _is_untouched(site):
                name = "" if site.screen_name in _NO_NAME else site.screen_name
                row = self._add_row(Room(site.site_name, name, site.HH_path, site.TS_path), saved=True)
                row.use.setChecked(site.enabled)
        self._show_page(0)

    # -- the steps

    @staticmethod
    def _page(title: str, text: str) -> tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        heading = QLabel(title)
        heading.setObjectName("pageTitle")
        layout.addWidget(heading)
        hint = QLabel(text)
        hint.setObjectName("mutedLabel")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        return page, layout

    def _look_page(self, theme_manager: Any) -> QWidget:
        page, layout = self._page(
            _("Welcome to FPDB"),
            _(
                "FPDB reads the hands you play and shows your results and statistics. Setting it up takes "
                "three short steps.\n\nFirst, choose a look. The screens are the same in all three, and you "
                "can change it later under Settings and more > View > Themes."
            ),
        )
        current = theme_manager.get_qt_material_theme()
        self.cards = LookCards(current if current in {look.theme for look in LOOKS} else DEFAULT_LOOK)
        self.cards.lookPicked.connect(lambda theme: theme_manager.set_qt_material_theme(theme, save=False))
        self.cards.activated.connect(self._next)
        layout.addWidget(self.cards)
        layout.addStretch(1)
        return page

    def _rooms_page(self) -> QWidget:
        page, layout = self._page(
            _("Where do you play?"),
            _(
                "FPDB needs your screen name, to know which player is you, and the folder where each room "
                "saves your hands. If a room has no such folder yet, turn on saving hand histories in that "
                "room's own settings."
            ),
        )
        self.search_label = QLabel(_("Looking for poker rooms on this computer…"))
        self.search_label.setWordWrap(True)
        layout.addWidget(self.search_label)
        holder = QWidget()
        self.rows_layout = QVBoxLayout(holder)
        self.rows_layout.setContentsMargins(0, 0, 8, 0)
        self.rows_layout.addStretch(1)
        self.room_area = QScrollArea()
        self.room_area.setWidgetResizable(True)
        self.room_area.setFrameShape(QFrame.Shape.NoFrame)
        self.room_area.setWidget(holder)
        layout.addWidget(self.room_area, 1)
        row = QHBoxLayout()
        self.room_list = QComboBox()
        self.room_list.setAccessibleName(_("Poker room to add"))
        sites = [site for site in self.config.supported_sites if _can_be_read(self.config, site)]
        for site in sorted(sites, key=lambda name: room_label(name).lower()):
            self.room_list.addItem(room_label(site), site)
        self.add_button = QPushButton(_("Add this room"))
        self.add_button.setAutoDefault(False)
        self.add_button.clicked.connect(self._add_picked_room)
        row.addWidget(QLabel(_("Another room:")))
        row.addWidget(self.room_list, 1)
        row.addWidget(self.add_button)
        layout.addLayout(row)
        self.problem_label = QLabel()
        self.problem_label.setObjectName("setupProblem")
        self.problem_label.setWordWrap(True)
        self.problem_label.hide()
        layout.addWidget(self.problem_label)
        return page

    def _start_page(self) -> QWidget:
        page, layout = self._page(_("Ready to go"), "")
        self.summary = page.findChildren(QLabel)[1]
        self.import_now = QCheckBox(_("Import the hands I have already played now"))
        self.import_now.setChecked(True)
        layout.addWidget(self.import_now)
        # The question the first start would otherwise ask in a window of its own (#445).
        self.updates: QCheckBox | None = None
        if self.config.get_check_for_updates() is None:
            self.updates = QCheckBox(_("Check once a day for a newer version of FPDB"))
            self.updates.setChecked(True)
            layout.addWidget(self.updates)
            note = QLabel(
                _(
                    "The check is one anonymous request to GitHub. It sends nothing about you or your hands, "
                    "and nothing is downloaded or installed."
                )
            )
            note.setObjectName("mutedLabel")
            note.setWordWrap(True)
            layout.addWidget(note)
        heading = QLabel(_("When you play"))
        heading.setObjectName("sectionHeading")
        layout.addWidget(heading)
        later = QLabel(
            _(
                "Auto Import adds new hands while you play.\n"
                "Live HUD shows statistics on the players at your table. It needs Auto Import on.\n"
                "Both are in the list on the left. To change your rooms, open Settings and more > Configure > "
                "Setup Guide."
            )
        )
        later.setWordWrap(True)
        layout.addWidget(later)
        layout.addStretch(1)
        return page

    def _buttons(self) -> QHBoxLayout:
        row = QHBoxLayout()
        self.later_button = QPushButton(_("Set up later"))
        self.later_button.setAutoDefault(False)
        self.later_button.clicked.connect(self.reject)
        self.back_button = QPushButton(_("Back"))
        self.back_button.setAutoDefault(False)
        self.back_button.clicked.connect(lambda: self._show_page(self.pages.currentIndex() - 1))
        self.next_button = QPushButton(_("Next"))
        self.next_button.setObjectName("primaryButton")
        self.next_button.setDefault(True)
        self.next_button.clicked.connect(self._next)
        row.addWidget(self.later_button)
        row.addStretch(1)
        row.addWidget(self.back_button)
        row.addWidget(self.next_button)
        return row

    # -- moving between them

    def _show_page(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        last = index == self.pages.count() - 1
        self.step_label.setText(_("Step {step} of {total}").format(step=index + 1, total=self.pages.count()))
        self.back_button.setVisible(index > 0)
        self.next_button.setText(_("Finish") if last else _("Next"))
        if last:
            self._sum_up()
        on_rooms = self.pages.currentWidget() is self.rooms_page
        if on_rooms and not self._search_started:
            self._search_started = True
            # After the page is drawn: looking through the disk can take a moment.
            QTimer.singleShot(50, self._search)
        # Not past the rooms before those found are there to be checked.
        self.next_button.setEnabled(not on_rooms or self._search_done)
        self.next_button.setFocus()

    def _next(self) -> None:
        if self.pages.currentWidget() is self.rooms_page and not self._rooms_are_complete():
            return
        if self.pages.currentIndex() == self.pages.count() - 1:
            self.accept()
        else:
            self._show_page(self.pages.currentIndex() + 1)

    def _rooms_are_complete(self) -> bool:
        for row in self.rows.values():
            problem = row.problem() if row.use.isChecked() else None
            if problem:
                self.problem_label.setText(problem)
                self.problem_label.show()
                self.room_area.ensureWidgetVisible(row)
                (row.folder if row.name.text().strip() else row.name).setFocus()
                return False
        self.problem_label.hide()
        return True

    def _sum_up(self) -> None:
        rooms = [room_label(room.site) for room in self.rooms()]
        if rooms:
            self.summary.setText(_("FPDB will read your hands from: {rooms}.").format(rooms=", ".join(rooms)))
        else:
            self.summary.setText(_("No poker room is set up yet, so there are no hands to read. You can go back and add one."))
        self.import_now.setVisible(bool(rooms))

    # -- the rooms

    def _search(self) -> None:
        try:
            found = find_rooms(self.config)
        except Exception:  # noqa: BLE001 - a room fpdb cannot find can still be added by hand
            log.exception("Could not look for installed poker rooms")
            found = []
        new = [room for room in found if room.site not in self.rows]
        for room in new:
            self._add_row(room)
        if found:
            self.search_label.setText(_("These rooms were found on this computer. Check that the names are yours."))
        elif self.rows:
            self.search_label.setText(_("No other poker room was found on this computer."))
        else:
            self.search_label.setText(_("No poker room was found on this computer. Pick yours below and add it."))
        self._search_done = True
        self.next_button.setEnabled(True)
        if self.focusWidget() is None:
            self.next_button.setFocus()

    def _add_row(self, room: Room, *, saved: bool = False) -> _RoomRow:
        row = _RoomRow(room, saved=saved)
        self.rows[room.site] = row
        self.rows_layout.insertWidget(self.rows_layout.count() - 1, row)
        index = self.room_list.findData(room.site)
        if index >= 0:
            self.room_list.removeItem(index)
        self.add_button.setEnabled(self.room_list.count() > 0)
        return row

    def _add_picked_room(self) -> None:
        site = self.room_list.currentData()
        if site:
            row = self._add_row(Room(site))
            row.name.setFocus()
            QTimer.singleShot(0, lambda: self.room_area.ensureWidgetVisible(row))

    def rooms(self) -> list[Room]:
        """The rooms to use, as filled in."""
        return [row.room() for row in self.rows.values() if row.use.isChecked()]

    def wants_import(self) -> bool:
        """Whether the player asked to import now, and there is a room to import from."""
        return bool(self.rooms()) and self.import_now.isChecked()


def apply_setup(config: Any, guide: SetupGuide) -> None:
    """Write what the finished guide says into ``config``, and save it."""
    rooms = {room.site: room for room in guide.rooms()}
    for name, site in config.supported_sites.items():
        room = rooms.get(name)
        if room is not None:
            # edit_site only: the other names a player gave a room stay as they are.
            config.edit_site(name, "True", room.screen_name, room.hh_path, room.ts_path)
        elif name in guide.rows or (rooms and site.enabled and _is_untouched(site)):
            # Unticked, or on in the template and never the player's.
            cx.set_attr(config.get_site_node(name), "enabled", "False")
    if guide.updates is not None:
        config.set_check_for_updates(guide.updates.isChecked())
    config.set_setup_done()


def run_first_setup(config: Any, theme_manager: Any, *, force: bool = False) -> bool:
    """Take a new player through the setup. True when they asked to import their hands now.

    ``force`` (``--initialrun``) opens it whatever the configuration says. A new player
    keeps the look on show however they leave the guide, so nothing is asked again at the
    next start; one who had chosen a look keeps that one unless they finish.
    """
    if not force and not needs_setup(config):
        return False
    current = theme_manager.get_qt_material_theme()
    if current not in {look.theme for look in LOOKS}:
        theme_manager.set_qt_material_theme(DEFAULT_LOOK, save=False)
    guide = SetupGuide(config, theme_manager)
    finished = guide.exec() == QDialog.DialogCode.Accepted
    if not finished and not needs_look_choice(config):
        theme_manager.set_qt_material_theme(current, save=False)
        if not config.is_setup_done():
            try:
                config.set_setup_done()
            except OSError:
                log.exception("Could not save that the setup guide was shown")
        return False
    # First: saving a theme reads the file again, and would drop what was not saved yet.
    theme_manager.set_qt_material_theme(theme_manager.get_qt_material_theme(), save=True)
    try:
        config.set_look_chosen()
        if not finished:
            config.set_setup_done()
            return False
        apply_setup(config, guide)
    except OSError as error:
        log.exception("Could not save the setup")
        QMessageBox.warning(
            None, _("Set up FPDB"), _("Your settings could not be saved:\n{reason}").format(reason=error)
        )
        return False
    return guide.wants_import()
