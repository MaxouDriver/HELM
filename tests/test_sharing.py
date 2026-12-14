"""Surplus sharing, power budget, water heater and VMC heater."""

from datetime import timedelta

import pytest
from engine import TEMPO_PRICES_2026_08 as P
from engine import BatteryMode, Rule, decide, heating_from_jump, hot_water_liters, solar_threshold
from helpers import BLUE, RED, S, at, boiler, snap, tempo, vmc

BLUE_DAYS = tempo(d20261214=BLUE, d20261215=BLUE, d20270414=BLUE, d20270415=BLUE)
RED_MONDAY = tempo(d20261206=BLUE, d20261207=RED, d20261208=BLUE)
SPRING = at(2027, 4, 14, 13)  # Wednesday, no heating, battery-only season


def run(now, tariff=BLUE_DAYS, mem=None, **kw):
    return decide(snap(now, **kw), tariff, S, mem)


# --- Surplus sharing --------------------------------------------------------------


def test_radiators_get_the_sun_before_the_battery_in_heating_season():
    # Red day at noon: the battery soaks 800 W of sun, nothing exported.
    d = run(at(2026, 12, 7, 12), tariff=RED_MONDAY, grid=0, battery_power=800, radiators_absorbable=1500)
    assert d.allocation.surplus == 800
    assert d.allocation.radiators_solar == 800
    assert d.allocation.battery == 0


def test_without_heating_need_the_battery_comes_first_then_the_water_heater():
    d = run(SPRING, grid=-500, battery_power=1000, soc=50)
    assert d.allocation.battery == 1000
    assert d.allocation.boiler == 500


def test_full_battery_leaves_everything_to_the_water_heater():
    d = run(SPRING, grid=-700, battery_power=0, soc=90)
    assert d.allocation.battery == 0
    assert d.allocation.boiler == 700


def test_radiators_budget_is_the_day_limit_minus_the_house():
    d = run(at(2026, 12, 14, 15), grid=1000)
    assert d.allocation.power_limit == 5200
    assert d.allocation.base_load == 1000
    assert d.allocation.radiators_budget == 4200


def test_radiators_budget_leaves_room_for_the_night_charge():
    d = run(at(2026, 12, 7, 3), tariff=RED_MONDAY, soc=20, grid=500)
    assert d.battery.mode is BatteryMode.QUICK_CHARGE
    assert d.allocation.radiators_budget == 6000 - 500 - 1000


def test_radiators_already_running_are_not_counted_in_the_base_load():
    d = run(at(2026, 12, 14, 15), grid=3000, radiators_power=2000)
    assert d.allocation.base_load == 1000


# --- Water heater -----------------------------------------------------------------


def test_solar_threshold_matches_the_adr_table():
    assert solar_threshold(1200, P.blue_hp, P.blue_hc, 0.03) == pytest.approx(434, abs=1)
    assert solar_threshold(1200, P.white_hp, P.white_hc, 0.03) == pytest.approx(428, abs=1)
    assert solar_threshold(1200, P.blue_hp, P.blue_hc, 0.0) == pytest.approx(216, abs=1)


def test_water_heater_heats_at_night():
    d = run(at(2026, 12, 14, 23), boiler=boiler(on=False))
    assert d.boiler.on is True
    d = run(at(2026, 12, 15, 5), boiler=boiler(on=True))
    assert d.boiler.on is False


def test_water_heater_starts_after_five_minutes_of_steady_surplus():
    t0 = SPRING
    d = run(t0, grid=-600, soc=90, boiler=boiler(), solar_radiation=600)
    assert d.boiler.on is False
    d = run(t0 + timedelta(minutes=3), grid=-650, soc=90, boiler=boiler(), solar_radiation=620, mem=d.memory)
    assert d.boiler.on is False
    d = run(t0 + timedelta(minutes=5), grid=-640, soc=90, boiler=boiler(), solar_radiation=610, mem=d.memory)
    assert d.boiler.on is True
    assert d.memory.boiler_solar_on


def test_battery_does_not_discharge_into_the_water_heater():
    t0 = SPRING
    d = run(t0, grid=-600, soc=90, boiler=boiler(), solar_radiation=600)
    d = run(t0 + timedelta(minutes=5), grid=-600, soc=90, boiler=boiler(), solar_radiation=600, mem=d.memory)
    d = run(
        t0 + timedelta(minutes=6), grid=50, soc=90, boiler=boiler(on=True, heating=True), mem=d.memory
    )
    assert d.battery.mode is BatteryMode.SMART_CHARGE_ONLY
    assert d.battery.rule is Rule.BOILER_ON_SOLAR


def test_passing_clouds_restart_the_wait():
    t0 = SPRING
    d = run(t0, grid=-600, soc=90, boiler=boiler(), solar_radiation=800)
    d = run(t0 + timedelta(minutes=5), grid=-600, soc=90, boiler=boiler(), solar_radiation=300, mem=d.memory)
    assert d.boiler.on is False
    assert d.boiler.reason == "sky not steady"


def test_water_heater_stops_after_import_then_rests():
    t0 = SPRING
    on = boiler(on=True, heating=True)
    d = run(t0, grid=-600, soc=90, boiler=boiler(), solar_radiation=600)
    d = run(t0 + timedelta(minutes=5), grid=-600, soc=90, boiler=boiler(), mem=d.memory)
    d = run(t0 + timedelta(minutes=10), grid=400, soc=90, boiler=on, mem=d.memory)
    assert d.boiler.on is True  # importing, but not for long yet
    d = run(t0 + timedelta(minutes=13), grid=400, soc=90, boiler=on, mem=d.memory)
    assert d.boiler.on is False
    d = run(t0 + timedelta(minutes=18), grid=-900, soc=90, boiler=boiler(), mem=d.memory)
    assert d.boiler.on is False
    assert "rest" in d.boiler.reason


def test_full_tank_is_left_alone_until_tonight():
    t0 = SPRING
    d = run(t0, grid=-600, soc=90, boiler=boiler(), solar_radiation=600)
    d = run(t0 + timedelta(minutes=5), grid=-600, soc=90, boiler=boiler(), mem=d.memory)
    d = run(t0 + timedelta(minutes=6), grid=-600, soc=90, boiler=boiler(on=True, heating=False), mem=d.memory)
    assert d.boiler.on is False
    assert d.memory.boiler_full_until == at(2027, 4, 14, 22, 15)


def test_no_solar_run_on_a_red_peak():
    d = run(at(2026, 12, 7, 13), tariff=RED_MONDAY, grid=-1500, soc=90, boiler=boiler())
    assert d.boiler.on is False
    assert d.allocation.boiler_threshold is None


def test_power_jump_tells_whether_the_element_heats():
    assert heating_from_jump(300, 1500, 1200) == (True, 1200)
    assert heating_from_jump(300, 320, 1200)[0] is False


def test_full_50_l_tank_gives_about_100_l_at_40_degrees():
    assert hot_water_liters(50, 65, 65) == pytest.approx(100)
    assert hot_water_liters(50, None, None) is None


# --- VMC heater -------------------------------------------------------------------


def test_vmc_heater_runs_on_steady_surplus_when_the_room_is_cool():
    t0 = at(2026, 12, 14, 12)
    d = run(t0, grid=-700, soc=90, vmc=vmc(temp=19))
    assert d.vmc.on is False
    d = run(t0 + timedelta(minutes=5), grid=-700, soc=90, vmc=vmc(temp=19), mem=d.memory)
    assert d.vmc.on is True


def test_vmc_heater_stops_when_the_room_is_warm():
    t0 = at(2026, 12, 14, 12)
    d = run(t0, grid=-700, soc=90, vmc=vmc(temp=19))
    d = run(t0 + timedelta(minutes=5), grid=-700, soc=90, vmc=vmc(temp=19), mem=d.memory)
    d = run(t0 + timedelta(minutes=20), grid=-100, soc=90, vmc=vmc(on=True, temp=21.6), mem=d.memory)
    assert d.vmc.on is False


def test_vmc_heater_in_manual_mode_is_left_alone():
    d = run(at(2026, 12, 14, 12), grid=-700, vmc=vmc(on=True, manual=True))
    assert d.vmc.on is None


def test_vmc_heater_comes_before_the_battery():
    t0 = at(2026, 12, 14, 12)
    d = run(t0, grid=0, battery_power=900, soc=50, vmc=vmc(temp=19))
    d = run(t0 + timedelta(minutes=5), grid=0, battery_power=900, soc=50, vmc=vmc(temp=19), mem=d.memory)
    assert d.vmc.on is True
    assert d.allocation.vmc == 600
    assert d.allocation.battery == 300
