"""The bitcoin prices' Qt side: download them off the GUI thread and say when they are there."""

from __future__ import annotations

import threading
import time
from collections.abc import Collection
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from fpdb_3_legacy import btc_prices

#: A download that failed, or a day whose price was not final yet, is not asked for again before this.
RETRY_SECONDS = 15 * 60


class PriceUpdater(QObject):
    """The price book every report reads, and the one download that may be running.

    ``updated(reached)`` is emitted from the download thread; Qt queues it to the
    receiver's thread. ``reached`` is False when the prices could not be read.
    """

    updated = Signal(bool)

    def __init__(self, book: btc_prices.PriceBook) -> None:
        super().__init__()
        self.book = book
        self.downloading = False
        self._last_attempt: float | None = None
        self._failed = False

    def request(self, days: Collection[str]) -> None:
        """Download what ``days`` lack, unless that is running or was just tried."""
        if self.downloading or not self.book.needs_update(days):
            return
        just_tried = self._last_attempt is not None and time.monotonic() - self._last_attempt < RETRY_SECONDS
        # A UTC day that just ended has its closing price now: that is worth asking at once.
        if just_tried and (self._failed or self.book.fetched_today()):
            return
        self.downloading = True
        self._last_attempt = time.monotonic()
        threading.Thread(target=self._run, name="fpdb-btc-prices", daemon=True).start()

    def _run(self) -> None:
        reached = False
        try:
            reached = self.book.update()
        finally:
            self._failed = not reached
            self.downloading = False
            self.updated.emit(reached)


_shared: list[PriceUpdater] = []


def shared_updater() -> PriceUpdater:
    """The application's updater, with its prices next to the configuration."""
    if not _shared:
        from fpdb_3_legacy.Configuration import CONFIG_PATH  # noqa: PLC0415 - computed when first imported

        _shared.append(PriceUpdater(btc_prices.PriceBook(Path(CONFIG_PATH) / btc_prices.FILE_NAME)))
    return _shared[0]
