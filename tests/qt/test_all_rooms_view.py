"""The "All rooms" hero: every room's players as one, with SwC chips in dollars."""

from __future__ import annotations

import pytest

from fpdb_3_legacy import Filters as filters_module
from fpdb_3_legacy.btc_price_updater import PriceUpdater
from fpdb_3_legacy.Filters import ALL_ROOMS, Filters

pytestmark = pytest.mark.qt

DAY = "2026-12-28"


class FakeBook:
    def __init__(self) -> None:
        self.rates: dict[str, float] = {}

    def chip_rates(self, days):
        return {day: self.rates[day] for day in days if day in self.rates}

    def needs_update(self, days) -> bool:
        return any(day not in self.rates for day in days)

    def fetched_today(self) -> bool:
        return bool(self.rates)

    def update(self) -> bool:
        self.rates[DAY] = 0.05
        return True


@pytest.fixture
def updater(qapp, monkeypatch):
    """The shared updater on a fake price book; its download runs when the test says so."""
    updater = PriceUpdater(FakeBook())
    started = []
    monkeypatch.setattr("threading.Thread.start", lambda thread: started.append(thread))
    monkeypatch.setattr(filters_module, "shared_updater", lambda: updater)
    updater.started = started
    return updater


@pytest.fixture
def two_rooms(fresh_db):
    sites = fresh_db.config.get_supported_sites()
    if len(sites) < 2:
        pytest.skip("the test configuration enables fewer than two rooms")
    ids = {}
    for site, name in zip(sites[:2], ("alice", "alice2"), strict=True):
        ids[site] = int(fresh_db.insertPlayer(name, fresh_db.get_site_id(site)[0][0], False))
        fresh_db.config.set_hero_aliases(site, [name])
    fresh_db.commit()
    return ids


def make_filters(qtbot, db) -> Filters:
    filters = Filters(db, {"Heroes": True, "Sites": True, "Button1": True})
    qtbot.addWidget(filters)
    return filters


def choose_all_rooms(filters: Filters) -> None:
    data = [filters.heroList.itemData(index) for index in range(filters.heroList.count())]
    filters.heroList.setCurrentIndex(data.index(ALL_ROOMS))
    filters.update_filters_for_hero()


def test_all_rooms_reads_the_hero_of_each_room(qtbot, fresh_db, two_rooms) -> None:
    filters = make_filters(qtbot, fresh_db)
    assert filters.heroList.currentData()[0] == "site_alias"  # a report still opens on one room

    choose_all_rooms(filters)

    assert dict(filters.get_selected_players()) == two_rooms


def test_a_single_room_is_not_converted(qtbot, fresh_db, two_rooms, updater) -> None:
    filters = make_filters(qtbot, fresh_db)
    assert filters.chip_rates({DAY}) == {}
    assert not updater.started


def test_the_report_loads_again_once_the_prices_are_there(qtbot, fresh_db, two_rooms, updater) -> None:
    filters = make_filters(qtbot, fresh_db)
    filters.apply_button = 1
    loads = []

    def load() -> None:
        request = filters.mark_applied()
        loads.append(filters.chip_rates({DAY}))
        filters.mark_displayed(request)

    filters.registerButton1Callback(load)
    choose_all_rooms(filters)
    filters.Button1.click()

    assert loads == [{}]
    assert "Downloading" in filters.applied_chips()[-1].text
    assert len(updater.started) == 1

    updater.started[0].run()

    assert loads == [{}, {DAY: 0.05}]
    assert "USD" in filters.applied_chips()[-1].text
    assert len(updater.started) == 1


def test_a_download_that_fails_says_so_and_does_not_loop(qtbot, fresh_db, two_rooms, updater, monkeypatch) -> None:
    monkeypatch.setattr(updater.book, "update", lambda: False)
    filters = make_filters(qtbot, fresh_db)
    filters.apply_button = 1

    def load() -> None:
        request = filters.mark_applied()
        filters.chip_rates({DAY})
        filters.mark_displayed(request)

    filters.registerButton1Callback(load)
    choose_all_rooms(filters)
    filters.Button1.click()
    updater.started[0].run()

    assert "not in USD" in filters.applied_chips()[-1].text
    assert len(updater.started) == 1


def test_prices_do_not_apply_edits_the_user_has_not_applied(qtbot, fresh_db, two_rooms, updater) -> None:
    filters = make_filters(qtbot, fresh_db)
    filters.apply_button = 1
    loads = []

    def load() -> None:
        request = filters.mark_applied()
        loads.append(filters.chip_rates({DAY}))
        filters.mark_displayed(request)

    filters.registerButton1Callback(load)
    choose_all_rooms(filters)
    filters.Button1.click()
    filters.heroList.setCurrentIndex(0)

    updater.started[0].run()

    assert loads == [{}]
    assert "refresh" in filters.applied_chips()[-1].text


def test_prices_do_not_apply_a_pending_all_players_box(qtbot, fresh_db, two_rooms, updater) -> None:
    filters = Filters(fresh_db, {"Heroes": True, "Sites": True, "Button1": True, "GroupsAll": True})
    qtbot.addWidget(filters)
    filters.apply_button = 1
    loads = []

    def load() -> None:
        request = filters.mark_applied()
        loads.append(filters.chip_rates({DAY}))
        filters.mark_displayed(request)

    filters.registerButton1Callback(load)
    choose_all_rooms(filters)
    filters.Button1.click()
    filters.cbGroups["allplayers"].setChecked(True)

    updater.started[0].run()

    assert loads == [{}]
    assert "refresh" in filters.applied_chips()[-1].text


def test_choosing_all_rooms_during_a_load_checks_every_room(qtbot, fresh_db, two_rooms) -> None:
    filters = make_filters(qtbot, fresh_db)
    filters.update_filters_for_hero()
    filters.mark_applied()  # still loading the single room

    choose_all_rooms(filters)

    assert all(filters.cbSites[site].isChecked() for site in two_rooms)


def test_the_same_prices_do_not_load_the_report_again(qtbot, fresh_db, two_rooms, updater) -> None:
    updater.book.rates[DAY] = 0.05
    filters = make_filters(qtbot, fresh_db)
    filters.apply_button = 1
    loads = []

    def load() -> None:
        request = filters.mark_applied()
        loads.append(filters.chip_rates({DAY}))
        filters.mark_displayed(request)

    filters.registerButton1Callback(load)
    choose_all_rooms(filters)
    filters.Button1.click()
    updater.updated.emit(True)
    assert loads == [{DAY: 0.05}]


def test_chips_without_a_day_are_said_not_to_be_in_dollars(qtbot, fresh_db, two_rooms, updater) -> None:
    filters = make_filters(qtbot, fresh_db)
    choose_all_rooms(filters)
    request = filters.mark_applied()
    assert filters.chip_rates(set(), undated=True) == {}
    filters.mark_displayed(request)
    assert "not in USD" in filters.applied_chips()[-1].text
    assert not updater.started


def test_the_view_is_no_configured_profile(qtbot, fresh_db, two_rooms) -> None:
    assert ALL_ROOMS[0] != "profile"
    filters = make_filters(qtbot, fresh_db)
    choose_all_rooms(filters)
    assert filters.getHeroes() == {}
    assert filters.get_selected_hero_profile() is filters.all_rooms
