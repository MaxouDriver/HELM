"""Battery rules R1-R5, R7, R9 and R10, one scenario per test.

Calendar: Monday 7 December 2026 is red (as it really was).
"""

from dataclasses import replace
from datetime import timedelta

import pytest
from engine import Alert, BatteryMode, Memory, Rule, Settings, decide
from helpers import BLUE, RED, WHITE, S, at, boiler, snap, tempo

RED_MONDAY = tempo(d20261206=BLUE, d20261207=RED, d20261208=BLUE)


def run(now, tariff=RED_MONDAY, mem=None, settings=S, **kw):
    return decide(snap(now, **kw), tariff, settings, mem)


# --- R1 / R9: grid charge before an expensive peak ------------------------------


def test_eve_of_red_day_waits_for_the_computed_start():
    d = run(at(2026, 12, 6, 22, 30), soc=20)
    assert d.battery.mode is BatteryMode.SMART_CHARGE_ONLY
    assert d.battery.rule is Rule.R9_WAIT_FOR_START
    # 70 % of 80 % x 2.28 kWh / 0.921 at 1 kW = 2.17 h, plus 1 h margin.
    assert abs((d.battery.charge_start - at(2026, 12, 7, 2, 50)).total_seconds()) < 60


def test_eve_of_red_day_charges_once_the_start_is_reached():
    d = run(at(2026, 12, 7, 3, 0), soc=20)
    assert d.battery.mode is BatteryMode.QUICK_CHARGE
    assert d.battery.rule is Rule.R1_GRID_CHARGE
    assert d.battery.charge_power == 1000
    assert d.memory.charging_for == at(2026, 12, 7, 6)


def test_charge_continues_once_started_even_if_the_start_moves_later():
    first = run(at(2026, 12, 7, 3, 0), soc=20)
    d = run(at(2026, 12, 7, 3, 5), soc=60, mem=first.memory)
    assert d.battery.mode is BatteryMode.QUICK_CHARGE


def test_charge_stops_at_target_and_stays_stopped():
    first = run(at(2026, 12, 7, 5, 0), soc=90)
    assert first.battery.mode is BatteryMode.SMART_CHARGE_ONLY
    assert first.battery.rule is Rule.R1_GRID_CHARGE
    d = run(at(2026, 12, 7, 5, 30), soc=88, mem=first.memory)
    assert d.battery.mode is BatteryMode.SMART_CHARGE_ONLY


def test_unknown_colour_on_the_eve_of_a_winter_weekday_charges_anyway():
    t = tempo(d20261207=BLUE)  # Monday known, Tuesday not published
    d = run(at(2026, 12, 8, 4, 0), tariff=t, soc=20)
    # 04:00 on Tuesday belongs to Monday's night: next peak is Tuesday, assumed red.
    assert d.battery.mode is BatteryMode.QUICK_CHARGE
    assert "assumed" in d.battery.reason


def test_unknown_colour_on_friday_evening_does_not_charge():
    t = tempo(d20261211=BLUE)
    d = run(at(2026, 12, 11, 23, 0), tariff=t, soc=20)
    assert d.battery.rule is Rule.R3_NIGHT_HOLD


def test_consecutive_red_days_charge_again_the_second_night():
    t = tempo(d20261207=RED, d20261208=RED)
    d = run(at(2026, 12, 8, 4, 0), tariff=t, soc=15)
    assert d.battery.mode is BatteryMode.QUICK_CHARGE


# --- R3: no grid charge otherwise, no night discharge ---------------------------


def test_night_before_white_day_holds_the_charge():
    t = tempo(d20261214=BLUE, d20261215=WHITE)
    d = run(at(2026, 12, 14, 23, 0), tariff=t, soc=40)
    assert d.battery.mode is BatteryMode.SMART_CHARGE_ONLY
    assert d.battery.rule is Rule.R3_NIGHT_HOLD


# --- R2 / R4 / R5: peak hours ---------------------------------------------------


def test_red_peak_discharges():
    d = run(at(2026, 12, 7, 10), soc=90, grid=900)
    assert d.battery.mode is BatteryMode.SMART_MATCHING
    assert d.battery.rule is Rule.R2_EXPENSIVE_PEAK
    assert (d.battery.soc_min, d.battery.soc_max) == (10, 90)


def test_red_peak_uses_the_wide_range_once_validated():
    d = run(at(2026, 12, 7, 10), settings=Settings(expensive_wide_range=True))
    assert (d.battery.soc_min, d.battery.soc_max) == (5, 100)


def test_blue_peak_gives_back_the_sun():
    t = tempo(d20261214=BLUE, d20261215=BLUE)
    d = run(at(2026, 12, 14, 18), tariff=t, grid=900)
    assert d.battery.mode is BatteryMode.SMART_MATCHING
    assert d.battery.rule is Rule.R4_SOLAR_CYCLE


def test_day_before_announced_red_keeps_the_sun():
    d = run(at(2026, 12, 6, 14), grid=900)
    assert d.battery.mode is BatteryMode.SMART_CHARGE_ONLY
    assert d.battery.rule is Rule.R5_KEEP_FOR_EXPENSIVE


def test_day_before_an_unpublished_colour_still_cycles():
    t = tempo(d20261214=BLUE)
    d = run(at(2026, 12, 14, 14), tariff=t, grid=900)
    assert d.battery.rule is Rule.R4_SOLAR_CYCLE


# --- R10: efficient discharge and peak shaving ----------------------------------


def test_small_draw_stops_the_discharge_once_it_lasts():
    t = tempo(d20261214=BLUE, d20261215=BLUE)
    d = run(at(2026, 12, 14, 15), tariff=t, grid=200)
    assert d.battery.rule is Rule.R4_SOLAR_CYCLE  # not for one reading
    d = run(at(2026, 12, 14, 15, 5), tariff=t, grid=200, mem=d.memory)
    assert d.battery.mode is BatteryMode.SMART_CHARGE_ONLY
    assert d.battery.rule is Rule.R10_LOW_DEMAND


def test_short_spikes_do_not_flip_the_battery_mode():
    t = tempo(d20261214=BLUE, d20261215=BLUE)
    d = run(at(2026, 12, 14, 15), tariff=t, grid=200)
    d = run(at(2026, 12, 14, 15, 5), tariff=t, grid=200, mem=d.memory)
    assert d.battery.rule is Rule.R10_LOW_DEMAND
    d = run(at(2026, 12, 14, 15, 6), tariff=t, grid=2000, mem=d.memory)  # kettle
    assert d.battery.rule is Rule.R10_LOW_DEMAND
    d = run(at(2026, 12, 14, 15, 8), tariff=t, grid=200, mem=d.memory)
    d = run(at(2026, 12, 14, 15, 12), tariff=t, grid=2000, mem=d.memory)
    assert d.battery.rule is Rule.R10_LOW_DEMAND  # the spike timer restarted


def test_discharge_keeps_going_inside_the_hysteresis():
    t = tempo(d20261214=BLUE, d20261215=BLUE)
    # Battery covers 300 W of a 300 W demand: still above 400 - 150.
    d = run(at(2026, 12, 14, 15), tariff=t, grid=0, battery_power=-300)
    d = run(at(2026, 12, 14, 15, 10), tariff=t, grid=0, battery_power=-300, mem=d.memory)
    assert d.battery.rule is Rule.R4_SOLAR_CYCLE


def test_cycling_radiators_still_discharge_the_battery():
    """1000 W on and off: 600 W on average, but never 5 min in a row above 400 W."""
    t = tempo(d20261214=WHITE, d20261215=WHITE)
    start = at(2026, 12, 14, 7)
    mem, modes = Memory(priority_discharge_active=False), []
    for minute in range(120):
        d = run(start + timedelta(minutes=minute), tariff=t, grid=1100 if minute % 6 < 3 else 100, mem=mem)
        mem = d.memory
        modes.append(d.battery.mode)
    assert modes[-90:] == [BatteryMode.SMART_MATCHING] * 90


def test_low_average_stays_held_despite_short_cycles():
    t = tempo(d20261214=WHITE, d20261215=WHITE)
    start = at(2026, 12, 14, 7)
    mem = Memory(priority_discharge_active=False)
    for minute in range(120):
        d = run(start + timedelta(minutes=minute), tariff=t, grid=1100 if minute % 10 == 5 else 100, mem=mem)
        mem = d.memory
        assert d.battery.rule is Rule.R10_LOW_DEMAND


@pytest.mark.parametrize("gap_seconds", [5, 60, 600])
def test_meter_dropout_does_not_flip_the_battery_mode(gap_seconds):
    t = tempo(d20261214=BLUE, d20261215=BLUE)
    start = at(2026, 12, 14, 15)
    held = run(start, tariff=t, grid=100, mem=Memory(priority_discharge_active=False))
    d = run(start + timedelta(seconds=gap_seconds), tariff=t, grid=None, mem=held.memory)
    assert d.battery.rule is Rule.R10_LOW_DEMAND
    assert (Alert.INPUT_MISSING in d.alerts) is (gap_seconds > 120)
    active = run(start, tariff=t, grid=900)
    d = run(start + timedelta(seconds=gap_seconds), tariff=t, grid=None, mem=active.memory)
    assert d.battery.rule is Rule.R4_SOLAR_CYCLE


def test_meter_dropout_does_not_restart_a_paused_grid_charge():
    heater = boiler(on=True, heating=True)
    d = run(at(2026, 12, 7, 3), soc=20, grid=5200, boiler=heater)
    assert d.battery.rule is Rule.POWER_LIMIT_SHIFT
    later = at(2026, 12, 7, 3) + timedelta(seconds=5)
    d2 = run(later, soc=20, grid=None, boiler=heater, mem=d.memory)
    assert d2.battery.rule is Rule.POWER_LIMIT_SHIFT
    assert d2.allocation.radiators_budget == d.allocation.radiators_budget


def test_meter_dropout_holds_the_demand_when_the_battery_stops():
    t = tempo(d20261214=BLUE, d20261215=BLUE)
    start = at(2026, 12, 14, 23)
    d = run(start, tariff=t, grid=5600, battery_power=-800)
    assert d.battery.rule is Rule.R10_PEAK_SHAVING
    d = run(start + timedelta(seconds=5), tariff=t, grid=None, battery_power=0, mem=d.memory)
    assert d.battery.rule is Rule.R10_PEAK_SHAVING
    assert d.details["grid_power"] == 6400


def test_red_peak_ignores_the_low_demand_gate():
    d = run(at(2026, 12, 7, 15), grid=100)
    assert d.battery.rule is Rule.R2_EXPENSIVE_PEAK


def test_night_peak_above_six_kw_is_shaved_and_held():
    t = tempo(d20261214=BLUE, d20261215=BLUE)
    d = run(at(2026, 12, 14, 23), tariff=t, grid=6400)
    assert d.battery.mode is BatteryMode.SMART_MATCHING
    assert d.battery.rule is Rule.R10_PEAK_SHAVING
    d2 = run(at(2026, 12, 14, 23, 3), tariff=t, grid=5000, battery_power=-800, mem=d.memory)
    assert d2.battery.rule is Rule.R10_PEAK_SHAVING
    d3 = run(at(2026, 12, 14, 23, 10), tariff=t, grid=4000, mem=d2.memory)
    assert d3.battery.rule is Rule.R3_NIGHT_HOLD


def test_grid_charge_is_shifted_when_the_water_heater_fills_the_limit():
    # 03:00 on the eve of red: water heater still heating, house at 4 kW.
    d = run(at(2026, 12, 7, 3), soc=20, grid=5200, boiler=boiler(on=True, heating=True))
    assert d.battery.mode is BatteryMode.SMART_CHARGE_ONLY
    assert d.battery.rule is Rule.POWER_LIMIT_SHIFT


# --- R7: charge that does not start ----------------------------------------------


def test_alert_when_the_grid_charge_has_not_started_after_15_min():
    first = run(at(2026, 12, 7, 3, 0), soc=20)
    d = run(at(2026, 12, 7, 3, 16), soc=20, battery_power=0, mem=first.memory)
    assert Alert.CHARGE_NOT_STARTED in d.alerts
    ok = run(at(2026, 12, 7, 3, 16), soc=25, battery_power=950, mem=first.memory)
    assert Alert.CHARGE_NOT_STARTED not in ok.alerts


def test_missing_grid_power_raises_an_alert():
    d = run(at(2026, 12, 7, 10), grid=None)
    assert Alert.INPUT_MISSING in d.alerts


def test_memory_is_a_plain_value():
    mem = replace(Memory(), charge_done_for=at(2026, 12, 7, 6))
    assert mem.charge_done_for.hour == 6
