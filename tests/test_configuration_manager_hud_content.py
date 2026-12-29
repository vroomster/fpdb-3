"""ConfigurationManager must see and adopt HUD profile edits (#741).

The HUD preferences dialog writes <ss>/<pu>/<hud_profile_rules> sections.
Before the fix, _identify_changes never compared them, so reload_config()
returned "No changes detected" without reloading, the manager kept a stale
DOM, and the next save from that DOM wiped the profile edit off the disk.
"""

from __future__ import annotations

import os
import shutil

import pytest

from fpdb_3_legacy import Configuration as Conf
from fpdb_3_legacy.ConfigurationManager import ConfigurationManager
from fpdb_3_legacy.hud_profiles import HudProfileRule

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
EXAMPLE = os.path.join(ROOT, "HUD_config.xml.example")

pytestmark = pytest.mark.skipif(not os.path.exists(EXAMPLE), reason="example config missing")


@pytest.fixture
def manager(tmp_path):
    ConfigurationManager._instance = None
    cfg_path = tmp_path / "HUD_config.xml"
    shutil.copy(EXAMPLE, cfg_path)
    m = ConfigurationManager()
    m.initialize(str(cfg_path))
    yield m, cfg_path
    ConfigurationManager._instance = None


def _first_ss(doc):
    return doc.getElementsByTagName("ss")[0]


def test_a_stat_set_only_edit_is_detected_and_adopted(manager) -> None:
    m, cfg_path = manager
    before = _first_ss(m.get_config().doc).getAttribute("rows")
    edited = str(int(before) + 1)

    # The dialog edits its own Config and saves; the manager only sees the file.
    editor = Conf.Config(file=str(cfg_path))
    _first_ss(editor.doc).setAttribute("rows", edited)
    editor.save()

    success, message, _restart = m.reload_config()

    assert success
    assert "No changes detected" not in message
    assert _first_ss(m.get_config().doc).getAttribute("rows") == edited


def test_no_detected_change_still_follows_the_file(manager, monkeypatch) -> None:
    # Even when change detection is blind to the edit, the manager's live
    # config must not stay behind the file: a later save() from it would
    # otherwise write the stale DOM back over the edit.
    m, cfg_path = manager
    monkeypatch.setattr(m, "_identify_changes", lambda _old, _new: [])

    editor = Conf.Config(file=str(cfg_path))
    _first_ss(editor.doc).setAttribute("rows", "9")
    editor.save()

    success, message, _restart = m.reload_config()

    assert success
    assert message == "No changes detected"
    assert _first_ss(m.get_config().doc).getAttribute("rows") == "9"


def test_a_later_host_save_does_not_wipe_the_profile_edit(manager) -> None:
    m, cfg_path = manager

    editor = Conf.Config(file=str(cfg_path))
    _first_ss(editor.doc).setAttribute("rows", "7")
    editor.save()
    m.reload_config()

    # What fpdb.reload_config() hands back to the host process.
    host = m.get_config()
    assert _first_ss(host.doc).getAttribute("rows") == "7"

    # The host saves again (site preferences, import filters, ...) without
    # touching the stat sets; the profile edit must survive on disk.
    host.save()
    reread = Conf.Config(file=str(cfg_path))
    assert _first_ss(reread.doc).getAttribute("rows") == "7"


def test_identify_changes_covers_popups_and_profile_rules(manager) -> None:
    m, cfg_path = manager
    old = Conf.Config(file=str(cfg_path))
    new = Conf.Config(file=str(cfg_path))

    pu_nodes = new.doc.getElementsByTagName("pu")
    if pu_nodes:
        pu_nodes[0].setAttribute("pu_class", "changed_class")
    new.hud_profile_rules = [HudProfileRule.from_mapping({"profile": "SomeProfile", "site": "Winamax"}, 0)]

    paths = [c.path for c in m._identify_changes(old, new)]

    assert "hud_profile_rules" in paths
    if pu_nodes:
        assert any(p.startswith("popup_windows.") for p in paths)


def test_check_pending_changes_sees_stat_set_edits(manager) -> None:
    m, cfg_path = manager
    editor = Conf.Config(file=str(cfg_path))
    _first_ss(editor.doc).setAttribute("rows", "8")

    changes = m.detect_changes_from_saved_state(editor)

    assert any(c.path.startswith("stat_sets.") for c in changes)


def test_import_intervals_reload_without_a_restart(manager) -> None:
    m, cfg_path = manager
    Conf.Config(file=str(cfg_path)).set_auto_import_intervals(7, 70)

    changes = m._identify_changes(m.get_config(), Conf.Config(file=str(cfg_path)))
    assert [(c.path, c.new_value) for c in changes] == [("import.interval", 7), ("import.intervalNoHud", 70)]
    success, _message, restart = m.reload_config()

    assert (success, restart) == (True, [])
    assert m.get_config().get_auto_import_intervals() == (7, 70)


def test_saving_intervals_keeps_what_the_hud_wrote_and_no_unfinished_edit(manager) -> None:
    _m, cfg_path = manager
    config = Conf.Config(file=str(cfg_path))
    hud = Conf.Config(file=str(cfg_path))
    _first_ss(hud.doc).setAttribute("rows", "9")
    hud.save()
    _first_ss(config.doc).setAttribute("cols", "77")  # an edit in a dialog, not accepted yet

    assert config.set_auto_import_intervals(7, 70) == (7, 70)

    saved = Conf.Config(file=str(cfg_path))
    assert _first_ss(saved.doc).getAttribute("rows") == "9"
    assert _first_ss(saved.doc).getAttribute("cols") != "77"
    assert saved.get_auto_import_intervals() == config.get_auto_import_intervals() == (7, 70)
    assert _first_ss(config.doc).getAttribute("cols") == "77"
    assert config.changed_on_disk(), "it still lacks what the HUD wrote"


def test_an_interval_left_out_keeps_its_value_in_the_file(manager) -> None:
    _m, cfg_path = manager
    config = Conf.Config(file=str(cfg_path))
    first = config.get_auto_import_intervals()[0]
    assert config.set_auto_import_intervals(with_hud=3) == (3, first), "never set, it was the same as the other"
    assert not config.changed_on_disk()

    Conf.Config(file=str(cfg_path)).set_auto_import_intervals(without_hud=120)
    assert config.set_auto_import_intervals(with_hud=4) == (4, 120)
    assert config.get_auto_import_intervals() == (4, 120)


def test_intervals_are_saved_to_a_file_without_an_import_section(manager) -> None:
    from fpdb_3_legacy import config_xml as cx

    _m, cfg_path = manager
    config = Conf.Config(file=str(cfg_path))
    doc = cx.parse_file(cfg_path)
    for node in cx.find_all(doc, "import"):
        cx.remove(doc, node)
    cfg_path.write_text(cx.to_xml(doc), encoding="utf-8")
    assert config.reload()

    config.set_auto_import_intervals(7, 70)
    assert Conf.Config(file=str(cfg_path)).get_auto_import_intervals() == (7, 70)


@pytest.mark.parametrize("problem", ["half a file", "disk full", "busy"])
def test_intervals_that_cannot_be_saved_stay_as_they_were(manager, monkeypatch, problem) -> None:
    from fpdb_3_legacy import interlocks

    _m, cfg_path = manager
    config = Conf.Config(file=str(cfg_path))
    before = config.get_auto_import_intervals()
    lock = interlocks.InterProcessLock(name="fpdb_config_file")
    if problem == "half a file":
        cfg_path.write_text("<half a file")
    elif problem == "disk full":
        monkeypatch.setattr(Conf, "_replace_with", lambda *_a, **_k: (_ for _ in ()).throw(OSError("disk full")))
    else:
        monkeypatch.setattr(interlocks.config_write_lock.__wrapped__, "__defaults__", (0.05,))
        assert lock.acquire("the HUD")
    text = cfg_path.read_text()
    try:
        with pytest.raises(OSError):
            config.set_auto_import_intervals(7, 70)
    finally:
        lock.release()
    assert cfg_path.read_text() == text
    assert config.get_auto_import_intervals() == before
