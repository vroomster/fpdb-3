"""What a bulk import keeps of its failures for "Review errors", beside their number."""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from fpdb_3_legacy import Importer as importer_module
from fpdb_3_legacy import failed_hand_debug
from fpdb_3_legacy.Configuration import Config
from fpdb_3_legacy.Database import Database
from fpdb_3_legacy.failed_hand_debug import FailedHandRegistry, failed_hand
from fpdb_3_legacy.Importer import Importer

REPO = Path(__file__).resolve().parent.parent
RESHUFFLE = REPO / "tests" / "fixtures" / "hands" / "winning" / "plo_reshuffle_2026.txt"


@pytest.fixture
def importer(monkeypatch) -> Importer:
    """An importer without a database; the test gives each file an outcome through ``run``."""
    bare = Importer.__new__(Importer)
    bare.settings = {}
    bare.mode = "bulk"
    bare.database = MagicMock(db_path=None)
    bare.database.getHandCount.return_value = 0
    bare.caller = None
    bare.pos_in_file = {}
    bare.progress_start_cb = bare.progress_update_cb = bare.progress_end_cb = MagicMock()
    for name in ("_start_equity_prefetch", "logImport", "_relocate_processed_file"):
        monkeypatch.setattr(bare, name, lambda *_args, **_kwargs: None, raising=False)
    return bare


def run(importer: Importer, *files: tuple) -> dict:
    """Import ``files``: (name, hands it fails on, exception that then ends it, file type)."""
    outcomes = {name: (hands, error) for name, hands, error, _ftype in files}
    importer.filelist = {
        name: SimpleNamespace(path=name, fileId=1, ftype=ftype, site=SimpleNamespace(name="Site"))
        for name, _hands, _error, ftype in files
    }

    def despatch(fpdbfile):
        hands, error = outcomes[fpdbfile.path]
        for text in hands:
            context = {"converter": "C", "mode": "bulk", "hand_index": 1, "failure_type": "error", "message": ""}
            importer._keep_for_review(failed_hand(site="Site", source=fpdbfile.path, raw_text=text, **context))
        if error is not None:
            raise error
        return (0, 0, 0, 0, len(hands), 0.1, "Site")

    importer._import_despatch = despatch
    importer.importFiles(None)
    return importer.file_results


def test_a_fatal_error_is_told_from_the_hands_captured_before_it(importer) -> None:
    results = run(importer, ("a", ["hand"], ValueError("bad date"), "hh"), ("b", ["hand"], None, "hh"))

    assert (results["a"].fatal, results["b"].fatal) == (True, False)
    assert [[hand.raw_text for hand in result.failed_hands] for result in results.values()] == [["hand"], ["hand"]]


def test_a_storage_fault_is_recorded_on_the_file_it_stopped(importer) -> None:
    fault = sqlite3.DatabaseError("database disk image is malformed")
    fault.sqlite_errorcode = sqlite3.SQLITE_CORRUPT

    results = run(importer, ("a", [], ValueError("bad date"), "hh"), ("b", [], fault, "hh"))

    assert [(result.fatal, result.storage_fault) for result in results.values()] == [(True, False), (False, True)]


def test_a_summary_that_raises_is_still_a_summary(importer) -> None:
    assert run(importer, ("a", [], ValueError("bad date"), "summary"))["a"].is_summary_file


def test_hands_past_the_limit_are_left_to_the_file(importer, monkeypatch) -> None:
    monkeypatch.setattr(importer_module, "MAX_REVIEW_HANDS", 3)
    files = (("a", ["1", "2"], None, "hh"), ("b", ["3", "4"], None, "hh"))

    for _import in range(2):  # the limit is for one import
        results = run(importer, *files)
        assert [(result.errors, len(result.failed_hands)) for result in results.values()] == [(2, 2), (2, 1)]


def test_every_file_keeps_its_own_failures_whatever_the_queue_does(tmp_path, monkeypatch) -> None:
    """The queue merges a repeated hand under its first file and drops the oldest ones."""
    monkeypatch.setattr(failed_hand_debug, "failed_hands", FailedHandRegistry(tmp_path / "queue.json"))
    monkeypatch.setattr(failed_hand_debug, "MAX_ENTRIES", 1)
    shutil.copyfile(REPO / "HUD_config.xml", tmp_path / "HUD_config.xml")
    config = Config(file=str(tmp_path / "HUD_config.xml"))
    params = config.get_db_parameters() | {
        "db-server": "sqlite",
        "db-backend": 4,
        "db-databaseName": str(tmp_path / "review.sqlite3"),
        "db-path": "",
    }
    config.get_db_parameters = lambda: params
    schema = Database(config)
    schema.recreate_tables()
    schema.close_connection()

    good = RESHUFFLE.read_text(encoding="utf-8").strip()
    bad = good.replace("Omaha Reshuffle", "Omaha Mystery")
    other = bad.replace("Hand #", "Hand #9", 1)
    importer = Importer(caller=None, settings={"testData": False, "threads": 1}, config=config, sql=None)
    importer.setMode("bulk")
    importer.setCallHud(False)
    importer.set_progress_callbacks(lambda _total: None, lambda _path, _count: None, lambda: None)
    paths = []
    for name, hands in (("a.txt", (good, bad, other)), ("b.txt", (bad,))):
        path = tmp_path / name
        path.write_text("\n\n\n".join(hands), encoding="utf-8")
        importer.addImportFile(str(path), "WinningPoker")
        paths.append(str(path))
    importer.runImport()
    importer.close()

    kept = {path: [hand.source for hand in result.failed_hands] for path, result in importer.file_results.items()}
    assert kept == {paths[0]: [paths[0]] * 2, paths[1]: [paths[1]]}
    assert [result.stored for result in importer.file_results.values()] == [1, 0]
