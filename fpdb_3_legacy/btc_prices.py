"""The bitcoin price of each day, for showing SwC Poker chips in dollars.

SwC plays in bitcoin: one chip is one microbitcoin, so 1,000,000 chips are one
bitcoin (https://swcpoker.club/posts/faq/swc-poker). fpdb stores those amounts
under the currency "mBTC", which is only a label: the number stored is a number
of chips, in hundredths. A hand is converted at the closing price of the UTC day
it was played on, so a past result does not move with the market.

SwC changed what a chip is worth when it relaunched in 2018. Hands from before
2019 are therefore never converted: they stay in chips, beside the dollars.

Privacy: the prices come from Coinbase's public API with no account and no
identifier. The dates asked for start at the same fixed day for everybody, or
at the first day still without a price; they never follow the hands played.

One price a day since 2019 is a few thousand short lines, kept in a JSON file
next to the configuration, not in the hand database. Qt-free.
"""

from __future__ import annotations

import json
import os
import threading
import urllib.request
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from fpdb_3_legacy.loggingFpdb import get_logger

log = get_logger("btc_prices")

SWC_SITE = "SealsWithClubs"
SWC_CURRENCY = "mBTC"
CHIPS_PER_BITCOIN = 1_000_000
#: The first day whose chips are known to be worth a microbitcoin.
FIRST_DAY = date(2019, 1, 1)

PRICES_URL = "https://api.exchange.coinbase.com/products/BTC-USD/candles?granularity=86400&start={start}&end={end}"
FILE_NAME = "btc_usd_daily.json"

#: Coinbase returns at most 300 days for one request.
_DAYS_PER_REQUEST = 300
_TIMEOUT_SECONDS = 15
#: How far back today may borrow a price: a new UTC day has none at first.
_BORROW_DAYS = 3

Reader = Callable[[str], Any]


def _read_json(url: str) -> Any:
    request = urllib.request.Request(url, headers={"User-Agent": "fpdb"})
    with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as response:  # nosec B310 - fixed https URL
        return json.load(response)


def _utc_today() -> date:
    return datetime.now(UTC).date()


def _parse_day(value: str) -> date | None:
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


class PriceBook:
    """The stored closing prices, by UTC day."""

    def __init__(self, path: Path, *, reader: Reader = _read_json, today: Callable[[], date] = _utc_today) -> None:
        self.path = path
        self._reader = reader
        self._today = today
        self._lock = threading.Lock()
        self._prices: dict[date, float] = {}
        #: The day of the last download: its price, and any later one, was not final yet.
        self._fetched_on: date | None = None
        self._load()

    def _load(self) -> None:
        try:
            stored = json.loads(self.path.read_text(encoding="utf-8"))
            prices = {date.fromisoformat(day): float(price) for day, price in stored["prices"].items()}
            fetched_on = date.fromisoformat(stored["fetched_on"])
        except FileNotFoundError:
            return
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            log.warning("The stored bitcoin prices are unreadable and will be downloaded again", exc_info=True)
            return
        self._prices = {day: price for day, price in prices.items() if price > 0}
        self._fetched_on = fetched_on

    def _save(self) -> None:
        stored = {
            "source": "Coinbase BTC-USD daily close (UTC)",
            "fetched_on": self._fetched_on.isoformat() if self._fetched_on else "",
            "prices": {day.isoformat(): self._prices[day] for day in sorted(self._prices)},
        }
        draft = self.path.with_suffix(".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            draft.write_text(json.dumps(stored, indent=0), encoding="utf-8")
            os.replace(draft, self.path)
        except OSError:
            log.warning("The bitcoin prices could not be stored", exc_info=True)

    def price(self, day: date) -> float | None:
        """The closing price of ``day``, or None: before 2019, in the future, or without a final price.

        Only today, which has not closed yet, takes the latest price there is.
        """
        today = self._today()
        if not FIRST_DAY <= day <= today:
            return None
        with self._lock:
            if day < today:
                final = self._fetched_on is not None and day < self._fetched_on
                return self._prices.get(day) if final else None
            for back in range(_BORROW_DAYS + 1):
                if (price := self._prices.get(day - timedelta(days=back))) is not None:
                    return price
        return None

    def chip_rates(self, days: Iterable[str]) -> dict[str, float]:
        """Dollars per chip for each of ``days`` (``YYYY-MM-DD``) that has a price."""
        rates = {}
        for text in days:
            day = _parse_day(text)
            price = self.price(day) if day is not None else None
            if price is not None:
                rates[text] = price / CHIPS_PER_BITCOIN
        return rates

    def needs_update(self, days: Iterable[str]) -> bool:
        """Whether a download could give one of ``days`` a price, or a final one.

        A day Coinbase left out of an earlier download is asked for again once a day.
        """
        today = self._today()
        with self._lock:
            for text in days:
                day = _parse_day(text)
                if day is None or not FIRST_DAY <= day <= today:
                    continue
                if self._fetched_on is None or day >= self._fetched_on:
                    return True
                if day not in self._prices and self._fetched_on < today:
                    return True
        return False

    def fetched_today(self) -> bool:
        """Whether the last download was made on the current UTC day."""
        return self._fetched_on == self._today()

    def _first_needed(self) -> date:
        """Where a download starts: the first day without a final price, whoever played on it."""
        day = FIRST_DAY
        while self._fetched_on is not None and day < self._fetched_on and day in self._prices:
            day += timedelta(days=1)
        return day

    def update(self) -> bool:
        """Download the days missing since the last time; False when they could not be read."""
        today = self._today()
        with self._lock:
            start = self._first_needed()
        found: dict[date, float] = {}
        try:
            while start <= today:
                end = min(start + timedelta(days=_DAYS_PER_REQUEST - 1), today)
                url = PRICES_URL.format(start=f"{start}T00:00:00Z", end=f"{end}T00:00:00Z")
                for candle in self._reader(url):
                    # [time, low, high, open, close, volume]
                    price = float(candle[4])
                    if price > 0:
                        found[datetime.fromtimestamp(int(candle[0]), UTC).date()] = price
                start = end + timedelta(days=1)
        except (OSError, ValueError, TypeError, IndexError, KeyError):
            log.warning("The bitcoin prices could not be downloaded", exc_info=True)
            return False
        if not found:
            log.warning("The bitcoin price download was empty")
            return False
        with self._lock:
            # A price read before its day was over must not pass for its close if this download
            # left the day out.
            if self._fetched_on is not None:
                self._prices = {day: price for day, price in self._prices.items() if day < self._fetched_on}
            self._prices.update(found)
            self._fetched_on = today
            self._save()
        return True
