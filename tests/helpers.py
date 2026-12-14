"""Builders shared by the scenario tests. Times are Europe/Paris wall clock."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from engine import BatteryInput, BoilerInput, Settings, Snapshot, TempoColor, TempoTariff, VmcInput

PARIS = ZoneInfo("Europe/Paris")
S = Settings()
BLUE, WHITE, RED = TempoColor.BLUE, TempoColor.WHITE, TempoColor.RED


def at(y, m, d, hh, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=PARIS)


def tempo(**days):
    """tempo(d20261207=RED, ...) -> TempoTariff with those known colours."""
    colors = {date(int(k[1:5]), int(k[5:7]), int(k[7:9])): v for k, v in days.items()}
    return TempoTariff(colors)


def snap(now, soc=50.0, grid=300.0, battery_power=0.0, boiler=None, vmc=None, **kw):
    return Snapshot(
        now=now,
        battery=BatteryInput(soc=soc, power=battery_power),
        grid_power=grid,
        boiler=boiler,
        vmc=vmc,
        **kw,
    )


def boiler(on=False, heating=None):
    return BoilerInput(relay_on=on, heating=heating)


def vmc(on=False, temp=19.0, manual=False):
    return VmcInput(relay_on=on, temperature=temp, manual=manual)
