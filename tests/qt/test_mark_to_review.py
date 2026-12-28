"""Mark to review never takes a favorite away, whatever the page last knew of the hand."""

# pylint: disable=redefined-outer-name  # pytest fixtures

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from fpdb_3_legacy.hand_annotation_actions import AnnotationActions
from fpdb_3_legacy.hand_bookmarks import REVIEW_REVIEWED, REVIEW_UNREVIEWED, HandBookmarkRepository
from tests.bookmark_db import open_bookmark_db
from tests.test_hand_bookmarks import _hand_ids

pytestmark = pytest.mark.qt


@pytest.fixture
def database(tmp_path):
    yield from open_bookmark_db(tmp_path)


@pytest.mark.parametrize("already", [None, REVIEW_UNREVIEWED, REVIEW_REVIEWED])
def test_a_hand_marked_in_another_window_stays_a_favorite(database, already) -> None:
    db = database
    repo = HandBookmarkRepository(db)
    hand_id = _hand_ids(db)[0]
    if already is not None:
        repo.mark(hand_id)
        repo.set_note_and_status(hand_id, "kept", already)
    # The page was read before that: it knows of no favorite.
    host = SimpleNamespace(
        db=db,
        annotation_column=SimpleNamespace(bookmarked=set(), of=lambda _hand_id: None),
        _annotation_refreshed=MagicMock(),
        _annotation_population_changed=MagicMock(),
    )

    assert AnnotationActions(host).mark_to_review(hand_id)

    bookmark = repo.get(hand_id)
    assert bookmark is not None
    assert bookmark.review_status == REVIEW_UNREVIEWED
    assert bookmark.note == ("" if already is None else "kept")
    host._annotation_refreshed.assert_called_once_with([hand_id])  # pylint: disable=protected-access
    host._annotation_population_changed.assert_called_once_with()  # pylint: disable=protected-access
