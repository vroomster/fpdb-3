"""The setup guide a new player is taken through once, and what it leaves in the settings."""

from __future__ import annotations

import shutil
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from PySide6.QtWidgets import QPushButton, QTreeWidget

from fpdb_3_legacy import Configuration, first_run_setup, looks
from fpdb_3_legacy.first_run_setup import Room, SetupGuide, apply_setup, needs_setup, run_first_setup

# pylint: disable=protected-access,redefined-outer-name  # the guide's own steps; pytest fixtures

pytestmark = pytest.mark.qt

ROOT = Path(__file__).resolve().parents[2]


class _Themes:
    def __init__(self) -> None:
        self.theme = self.saved = "dark_teal.xml"

    def get_qt_material_theme(self) -> str:
        return self.theme

    def set_qt_material_theme(self, theme: str, save: bool = True) -> bool:
        self.theme = theme
        if save:
            self.saved = theme
        return True


@pytest.fixture
def config(tmp_path) -> Any:
    """The settings of a new installation: the shipped template."""
    path = tmp_path / "HUD_config.xml"
    shutil.copyfile(ROOT / "HUD_config.xml.example", path)
    return Configuration.Config(file=str(path))


@pytest.fixture
def folder(tmp_path) -> str:
    hands = tmp_path / "hands"
    hands.mkdir()
    return str(hands)


def _found(monkeypatch, *rooms: Room) -> None:
    monkeypatch.setattr(first_run_setup, "find_rooms", lambda _config: list(rooms))


def _guide(qtbot, config, **options) -> SetupGuide:
    guide = SetupGuide(config, **options)
    qtbot.addWidget(guide)
    return guide


def _reread(config) -> Any:
    return Configuration.Config(file=config.file)


def test_the_template_needs_the_setup_and_a_named_room_does_not(config) -> None:
    assert needs_setup(config)
    config.supported_sites["WinningPoker"].enabled = True  # "Hero", in a room that is on
    assert not needs_setup(config)
    config.supported_sites["WinningPoker"].enabled = False
    config.supported_sites["Winamax"].screen_name = "me"
    assert not needs_setup(config)


def test_an_explicit_settings_file_is_no_first_start(config, monkeypatch) -> None:
    config.edit_site("WinningPoker", "True", "me", "C:/hands", "")
    config.save()
    again = _reread(config)
    assert again.example_copy  # what the old message went by
    monkeypatch.setattr(SetupGuide, "exec", lambda _guide: pytest.fail("the guide opened"))
    assert not run_first_setup(again, _Themes())


def test_the_whole_guide(qtbot, config, folder, monkeypatch) -> None:
    _found(monkeypatch, Room("WinningPoker", "me", folder, ""))
    themes = _Themes()

    def go_through(guide: SetupGuide) -> int:
        qtbot.addWidget(guide)
        guide.cards.cards["graphite_felt.xml"].click()
        assert (themes.theme, themes.saved) == ("graphite_felt.xml", "dark_teal.xml")
        guide.next_button.click()
        guide.next_button.click()  # nothing yet: the rooms are still being looked for
        assert guide.pages.currentWidget() is guide.rooms_page
        qtbot.waitUntil(lambda: "WinningPoker" in guide.rows)
        guide.next_button.click()
        assert guide.next_button.text() == "Finish"
        assert "ACR Poker" in guide.summary.text()
        guide.updates.setChecked(False)
        guide.next_button.click()
        return guide.result()

    monkeypatch.setattr(SetupGuide, "exec", go_through)
    assert run_first_setup(config, themes)
    assert themes.saved == "graphite_felt.xml"
    saved = _reread(config)
    room = saved.supported_sites["WinningPoker"]
    assert (room.enabled, room.screen_name) == (True, "me")
    assert Path(room.HH_path) == Path(folder) == Path(room.TS_path)
    assert not saved.supported_sites["PokerStars"].enabled  # on in the template, never the player's
    assert saved.get_check_for_updates() is False
    assert not needs_setup(saved)
    assert not looks.needs_look_choice(saved)


def test_leaving_the_guide_is_an_answer(qtbot, config, monkeypatch) -> None:
    monkeypatch.setattr(SetupGuide, "exec", lambda guide: (qtbot.addWidget(guide), 0)[1])
    themes = _Themes()
    assert not run_first_setup(config, themes)
    saved = _reread(config)
    assert not needs_setup(saved)
    assert not looks.needs_look_choice(saved)
    assert themes.saved == looks.DEFAULT_LOOK
    assert saved.supported_sites["PokerStars"].enabled  # no room was touched
    assert saved.get_check_for_updates() is None  # still to be asked
    monkeypatch.setattr(SetupGuide, "exec", lambda guide: (qtbot.addWidget(guide), pytest.fail("opened"))[1])
    assert not run_first_setup(saved, themes)


def test_the_command_line_opens_it_again(qtbot, config, monkeypatch) -> None:
    config.set_setup_done()
    opened = []
    monkeypatch.setattr(SetupGuide, "exec", lambda guide: (qtbot.addWidget(guide), opened.append(guide), 0)[2])
    run_first_setup(config, _Themes(), force=True)
    assert opened


def test_a_room_lacking_something_holds_the_guide(qtbot, config, folder, monkeypatch) -> None:
    _found(monkeypatch)
    guide = _guide(qtbot, config)
    qtbot.waitUntil(lambda: "No poker room was found" in guide.search_label.text())
    guide.room_list.setCurrentIndex(guide.room_list.findData("Winamax"))
    guide.add_button.click()
    row = guide.rows["Winamax"]
    assert guide.room_list.findData("Winamax") < 0

    def refused(words: str) -> bool:
        guide.next_button.click()
        return guide.pages.currentWidget() is guide.rooms_page and words in guide.problem_label.text()

    assert refused("screen name")
    row.name.setText("me")
    assert refused("Choose the hand history folder")
    row.folder.setText(folder + "/nowhere")
    assert refused("does not exist")
    row.use.setChecked(False)
    guide.next_button.click()
    assert guide.pages.currentWidget() is not guide.rooms_page
    assert guide.import_now.isHidden()  # nothing to import from


def test_opened_again_it_keeps_what_was_set_up(qtbot, config, folder, monkeypatch) -> None:
    config.edit_site("Winamax", "True", "me", folder, folder + "/summaries")
    config.edit_site("PokerStars", "True", "stars", folder, folder)
    config.set_hero_aliases("Winamax", ["me", "old me"])
    config.save()
    config = _reread(config)
    _found(monkeypatch, Room("Winamax", "someone else", "/elsewhere"))
    guide = _guide(qtbot, config)
    assert guide.cards is None  # the look has its own menu by now
    qtbot.waitUntil(lambda: "found on this computer" in guide.search_label.text())
    assert set(guide.rows) == {"Winamax", "PokerStars"}
    guide.rows["PokerStars"].use.setChecked(False)
    apply_setup(config, guide)
    saved = _reread(config).supported_sites
    assert saved["Winamax"].hero_aliases == ["me", "old me"]
    assert Path(saved["Winamax"].TS_path) == Path(folder, "summaries")
    assert (saved["PokerStars"].enabled, saved["PokerStars"].screen_name) == (False, "stars")


def test_the_rooms_found_are_named_as_in_the_settings(config, monkeypatch) -> None:
    def result(folder: str, **more) -> dict[str, Any]:
        return {"detected": True, "hhpath": folder, "heroname": "me", "tspath": "", **more}

    nothing = {"detected": False, "hhpath": "", "heroname": "", "tspath": ""}
    detector = SimpleNamespace(
        get_all_pokerstars_variants=lambda: [result("/uk", variant="PokerStarsUK"), result("/xx", variant="New one")],
        get_all_ipoker_skins=lambda: [result("/bet", skin="Bet365.fr Poker")],
        get_all_partypoker_skins=list,
        get_site_info=lambda network: result("/acr") if network == "ACR" else nothing,
    )
    monkeypatch.setattr(first_run_setup, "DetectInstalledSites", lambda config: detector)
    found = {room.site: room.hh_path for room in first_run_setup.find_rooms(config)}
    assert found == {"PokerStars.UK": "/uk", "PokerStars": "/xx", "Bet365.fr Poker": "/bet", "WinningPoker": "/acr"}


def test_every_configured_folder_is_imported_once(qtbot) -> None:
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QLineEdit, QWidget

    from fpdb_3_legacy.GuiBulkImport import GuiBulkImport

    tab = GuiBulkImport.__new__(GuiBulkImport)
    QWidget.__init__(tab)
    qtbot.addWidget(tab)
    tab.import_tree = QTreeWidget()
    qtbot.addWidget(tab.import_tree)
    tab.import_tree.setSelectionMode(QTreeWidget.SelectionMode.MultiSelection)
    tab.import_tree.itemSelectionChanged.connect(tab._check_selected_rows)
    tab.importDir = QLineEdit("/a")
    qtbot.addWidget(tab.importDir)
    for label, path in (("A", "/a"), ("A (Tourney)", "/a/"), ("B", "/b")):
        tab._add_import_row(label, path, QIcon())
    tab.load_button = QPushButton()
    qtbot.addWidget(tab.load_button)
    picked: list[str] = []
    tab.load_clicked = lambda: picked.extend(item.text(0) for item in tab.import_tree.selectedItems())
    assert not tab.import_configured_folders()  # nothing runs here
    assert picked == ["A", "B"]
    assert tab.importDir.text() == ""


def test_dismissing_a_forced_guide_keeps_the_theme(qtbot, config, monkeypatch) -> None:
    config.set_look_chosen()
    monkeypatch.setattr(SetupGuide, "exec", lambda guide: (qtbot.addWidget(guide), 0)[1])
    themes = _Themes()
    assert not run_first_setup(config, themes, force=True)
    assert (themes.theme, themes.saved) == ("dark_teal.xml", "dark_teal.xml")
    assert _reread(config).is_setup_done()


@pytest.mark.parametrize(
    ("saved", "before", "typed", "summaries"),
    [
        (True, "/summaries", "/hands/", "/summaries"),
        (True, "/summaries", "/other", "/summaries"),  # a folder of its own, not shown in the guide
        (True, "/hands", "/other", "/other"),
        (False, "/summaries", "/hands/", "/summaries"),
        (False, "/summaries", "/other", "/other"),
        (False, "", "/hands", "/hands"),
    ],
)
def test_which_summary_folder_a_room_gets(qtbot, saved, before, typed, summaries) -> None:
    row = first_run_setup._RoomRow(Room("Winamax", "me", "/hands", before), saved=saved)
    qtbot.addWidget(row)
    row.folder.setText(typed)
    assert row.room().ts_path == summaries


def test_a_folder_in_the_home_is_saved_in_full(qtbot) -> None:
    row = first_run_setup._RoomRow(Room("Winamax", "me", "~/hands"))
    qtbot.addWidget(row)
    assert row.room().hh_path == str(Path("~/hands").expanduser())


def test_with_every_room_off_there_is_no_default_folder(config) -> None:
    for site in config.supported_sites.values():
        site.enabled = False
    assert config.get_default_paths()["hud-defaultPath"] == Configuration.MISSING_DEFAULT_PATH


def test_a_room_turned_off_stays_off_when_it_is_found(qtbot, config, folder, monkeypatch) -> None:
    config.edit_site("Winamax", "False", "me", folder, folder)
    config.edit_site("Betclic", "True", "", folder, folder)  # on, with a folder but no name
    config.save()
    config = _reread(config)
    _found(monkeypatch, Room("Winamax", "someone else", "/elsewhere"))
    guide = _guide(qtbot, config)
    qtbot.waitUntil(lambda: guide.next_button.isEnabled())
    assert {site: row.use.isChecked() for site, row in guide.rows.items()} == {"Winamax": False, "Betclic": True}
    guide.rows["Betclic"].name.setText("me")
    apply_setup(config, guide)
    saved = _reread(config).supported_sites
    assert (saved["Winamax"].enabled, saved["Winamax"].screen_name) == (False, "me")
    assert Path(saved["Winamax"].HH_path) == Path(folder)
    assert saved["Betclic"].enabled


def test_rooms_without_a_converter_are_not_offered(qtbot, config, monkeypatch) -> None:
    _found(monkeypatch)
    guide = _guide(qtbot, config)
    assert guide.room_list.findData("Full Tilt Poker") < 0
    assert guide.room_list.findData("PokerStars.UK") >= 0  # through its network's


def test_one_installation_is_one_room(tmp_path, monkeypatch) -> None:
    path = tmp_path / "HUD_config.xml"
    shutil.copyfile(ROOT / "HUD_config.xml", path)  # has ACR under three names
    config = Configuration.Config(file=str(path))
    for name in ("Americas Cardroom", "ACR Poker", "WinningPoker"):
        config.supported_sites[name].enabled = False
        config.supported_sites[name].screen_name = ""
    acr = {"detected": True, "hhpath": "/acr", "heroname": "me", "tspath": "", "skin": "ACR Poker"}
    detector = SimpleNamespace(
        get_all_pokerstars_variants=list,
        get_all_ipoker_skins=list,
        get_all_partypoker_skins=list,
        get_site_info=lambda network: acr if network == "ACR" else None,
    )
    monkeypatch.setattr(first_run_setup, "DetectInstalledSites", lambda config: detector)
    assert [room.site for room in first_run_setup.find_rooms(config)] == ["ACR Poker"]
    config.supported_sites["WinningPoker"].screen_name = "me"  # the one in use
    assert [room.site for room in first_run_setup.find_rooms(config)] == ["WinningPoker"]


def test_a_reload_stays_on_the_database_of_the_command_line(monkeypatch) -> None:
    from fpdb_3_legacy import ConfigurationManager as module

    asked: list[Any] = []

    def load(**options):
        asked.append(options)
        raise ValueError

    monkeypatch.setattr(module.Configuration, "Config", load)
    manager = object.__new__(module.ConfigurationManager)
    for name, value in vars(module.ConfigurationManager()).items():
        setattr(manager, name, value)
    manager.initialized, manager._config, manager._config_file_path = True, object(), "file.xml"
    manager.database_name = "other"
    manager.reload_config()
    assert asked == [{"file": "file.xml", "dbname": "other"}]


def test_the_old_message_is_gone() -> None:
    source = (ROOT / "fpdb_3_legacy" / "fpdb.pyw").read_text(encoding="utf-8")
    assert "Config file has been created" not in source
