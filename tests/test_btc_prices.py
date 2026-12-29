"""The stored bitcoin prices that turn SwC chips into dollars."""

from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime, timedelta

from fpdb_3_legacy.btc_prices import FIRST_DAY, PriceBook

TODAY = date(2026, 12, 29)
GAP = datetime(2026, 12, 20, tzinfo=UTC).timestamp()


class Market:
    """Coinbase's answer: a price for every day asked for, and the URLs that asked."""

    def __init__(self, price: float = 50_000.0) -> None:
        self.price = price
        self.urls: list[str] = []

    def __call__(self, url: str) -> list[list[float]]:
        self.urls.append(url)
        start, end = (date.fromisoformat(day) for day in re.findall(r"(\d{4}-\d\d-\d\d)T", url))
        days = [start + timedelta(days=n) for n in range((end - start).days + 1)]
        assert len(days) <= 300
        return [
            [int(datetime(d.year, d.month, d.day, tzinfo=UTC).timestamp()), 1.0, 2.0, 3.0, self.price, 4.0]
            for d in days
        ]


def test_first_download_is_the_same_range_for_everybody_then_only_new_days(tmp_path) -> None:
    market = Market()
    today = [TODAY]
    book = PriceBook(tmp_path / "p.json", reader=market, today=lambda: today[0])
    assert book.needs_update(["2026-12-29"])
    assert book.update()
    assert f"start={FIRST_DAY}T" in market.urls[0]
    assert len(market.urls) == 10
    assert book.chip_rates(["2026-12-29"]) == {"2026-12-29": 0.05}

    market.urls.clear()
    today[0] = TODAY + timedelta(days=2)
    reopened = PriceBook(tmp_path / "p.json", reader=market, today=lambda: today[0])
    assert reopened.update()
    assert len(market.urls) == 1
    assert "start=2026-12-29T" in market.urls[0]  # the day whose price was not final


def test_a_past_day_is_final_and_the_day_of_the_download_is_not(tmp_path) -> None:
    book = PriceBook(tmp_path / "p.json", reader=Market(), today=lambda: TODAY)
    book.update()
    assert not book.needs_update(["2026-12-28"])
    assert book.needs_update(["2026-12-29"])


def test_chips_from_before_2019_are_never_priced(tmp_path) -> None:
    book = PriceBook(tmp_path / "p.json", reader=Market(), today=lambda: TODAY)
    book.update()
    assert book.chip_rates(["2013-04-09", "2018-12-31", "nonsense"]) == {}
    assert not book.needs_update(["2013-04-09", "nonsense"])


def test_only_today_borrows_a_price(tmp_path) -> None:
    path = tmp_path / "p.json"
    prices = {"2026-12-26": 40_000, "2026-12-27": 41_000, "2026-12-28": 42_000}
    path.write_text(json.dumps({"fetched_on": "2026-12-28", "prices": prices}), encoding="utf-8")
    book = PriceBook(path, reader=Market(), today=lambda: TODAY)
    # The 28th was still trading when its price was read, so it is not that day's close.
    assert book.chip_rates(["2026-12-27", "2026-12-28", "2026-12-29"]) == {
        "2026-12-27": 0.041,
        "2026-12-29": 0.042,
    }
    assert book.needs_update(["2026-12-28"])


def test_a_price_read_during_its_day_never_becomes_the_close(tmp_path) -> None:
    today = [date(2026, 12, 20)]
    market = Market()
    market_with_gap = lambda url: [row for row in market(url) if row[0] != GAP or today[0] < TODAY]  # noqa: E731
    book = PriceBook(tmp_path / "p.json", reader=market_with_gap, today=lambda: today[0])
    assert book.update()
    assert book.chip_rates(["2026-12-20"]) == {"2026-12-20": 0.05}
    today[0] = TODAY
    assert book.update()
    assert book.chip_rates(["2026-12-20"]) == {}


def test_a_day_to_come_has_no_price(tmp_path) -> None:
    book = PriceBook(tmp_path / "p.json", reader=Market(), today=lambda: TODAY)
    book.update()
    assert book.chip_rates(["2026-12-30"]) == {}


def test_a_day_missing_from_a_download_is_asked_again_once_a_day(tmp_path) -> None:
    path = tmp_path / "p.json"
    days = [FIRST_DAY + timedelta(days=n) for n in range((TODAY - FIRST_DAY).days)]
    prices = {day.isoformat(): 40_000 for day in days if day != date(2026, 12, 20)}
    path.write_text(json.dumps({"fetched_on": "2026-12-28", "prices": prices}), encoding="utf-8")
    market = Market()
    market_with_gap = lambda url: [row for row in market(url) if row[0] != GAP]  # noqa: E731
    book = PriceBook(path, reader=market_with_gap, today=lambda: TODAY)
    assert book.chip_rates(["2026-12-20"]) == {}
    assert book.needs_update(["2026-12-20"])
    assert book.update()
    assert len(market.urls) == 1
    assert "start=2026-12-20T" in market.urls[0]
    assert not book.needs_update(["2026-12-20"])


def test_a_failed_download_and_an_unreadable_file_leave_no_price(tmp_path) -> None:
    path = tmp_path / "p.json"
    path.write_text("not json", encoding="utf-8")

    def offline(_url: str) -> None:
        raise OSError

    book = PriceBook(path, reader=offline, today=lambda: TODAY)
    assert not book.update()
    assert book.chip_rates(["2026-12-28"]) == {}
    assert path.read_text(encoding="utf-8") == "not json"
