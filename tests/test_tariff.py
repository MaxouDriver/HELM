"""Tempo slots, colour estimates and price-data warnings."""

from datetime import date

from engine import TEMPO_PRICES_2026_08 as P
from engine import Alert, TempoTariff, parse_color, tempo_day
from engine.tariff import current_slot, estimate_color, grid_charge_pays, next_peak_block
from helpers import BLUE, RED, WHITE, at, tempo


def test_tempo_day_starts_at_six():
    assert tempo_day(at(2026, 12, 8, 5, 59)) == date(2026, 12, 7)
    assert tempo_day(at(2026, 12, 8, 6, 0)) == date(2026, 12, 8)


def test_night_is_billed_at_the_colour_of_the_day_that_started_at_six():
    t = tempo(d20261207=RED, d20261208=BLUE)
    slot = current_slot(t.slots(at(2026, 12, 8, 3)), at(2026, 12, 8, 3))
    assert slot.price == P.red_hc
    assert not slot.peak


def test_next_peak_block_from_the_evening_is_tomorrow():
    t = tempo(d20261206=BLUE, d20261207=RED)
    now = at(2026, 12, 6, 22, 30)
    block = next_peak_block(t.slots(now), now)
    assert [s.price for s in block] == [P.red_hp]
    assert block[0].start == at(2026, 12, 7, 6)


def test_unknown_weekday_colour_in_winter_is_assumed_red():
    assert estimate_color(date(2026, 12, 8)) is RED  # Tuesday


def test_unknown_colour_on_weekend_or_summer_is_assumed_blue():
    assert estimate_color(date(2026, 12, 12)) is BLUE  # Saturday
    assert estimate_color(date(2026, 7, 7)) is BLUE


def test_estimated_slots_are_flagged_uncertain():
    t = tempo(d20261207=BLUE)
    now = at(2026, 12, 7, 23)
    block = next_peak_block(t.slots(now), now)
    assert block[0].price == P.red_hp
    assert not block[0].certain


def test_parse_color_reads_jour_tempo_and_english():
    assert parse_color("rouge") is RED
    assert parse_color("White") is WHITE
    assert parse_color("unknown") is None


def test_grid_charge_pays_only_for_red_peaks():
    eff, wear, margin = 0.792, 0.02, 0.05
    assert grid_charge_pays(P.blue_hc, P.red_hp, eff, wear, margin)
    assert grid_charge_pays(P.red_hc, P.red_hp, eff, wear, margin)
    assert not grid_charge_pays(P.blue_hc, P.white_hp, eff, wear, margin)
    assert not grid_charge_pays(P.blue_hc, P.blue_hp, eff, wear, margin)


def test_stale_price_grid_raises_an_alert():
    t = TempoTariff({})
    assert Alert.PRICE_GRID_STALE not in t.warnings(at(2026, 12, 14, 10))
    assert Alert.PRICE_GRID_STALE in t.warnings(at(2027, 3, 1, 10))


def test_missing_colour_for_tomorrow_in_the_evening_raises_an_alert():
    t = tempo(d20261214=BLUE)
    assert Alert.TEMPO_COLOR_UNKNOWN not in t.warnings(at(2026, 12, 14, 12))
    assert Alert.TEMPO_COLOR_UNKNOWN in t.warnings(at(2026, 12, 14, 20, 30))
    # Friday evening: Saturday is never red, nothing to worry about.
    assert Alert.TEMPO_COLOR_UNKNOWN not in tempo(d20261211=BLUE).warnings(at(2026, 12, 11, 21))
