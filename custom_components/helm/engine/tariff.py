"""Abstract tariff and the EDF Tempo implementation.

The rules speak in prices, not in colours: a provider returns the price of
each time slot of today and tomorrow. Tempo is only one implementation.

Tempo, as billed since 1 August 2026:
- a "Tempo day" runs from 06:00 to 06:00 the next day;
- peak hours (HP) 06:00-22:00, off-peak (HC) 22:00-06:00, both billed at
  the colour of the Tempo day that started at 06:00;
- red days fall on weekdays (Monday-Friday) between 1 November and 31 March.

An unknown colour is replaced by an estimate flagged ``certain=False``. The
estimate is pessimistic in the red season (weekday -> red): a missed red day
costs about 1 €, a useless charge on a blue day less than a cent.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from typing import Protocol

from .model import Alert


@dataclass(frozen=True)
class PriceSlot:
    start: datetime
    end: datetime
    price: float  # €/kWh
    peak: bool
    certain: bool = True
    label: str = ""

    def contains(self, moment: datetime) -> bool:
        return self.start <= moment < self.end


class TariffProvider(Protocol):
    def slots(self, now: datetime) -> list[PriceSlot]:
        """Consecutive slots from the one containing ``now``, through tomorrow."""

    def warnings(self, now: datetime) -> tuple[Alert, ...]:
        """Problems with the price data itself (stale grid, missing colour)."""


class TempoColor(StrEnum):
    BLUE = "blue"
    WHITE = "white"
    RED = "red"


# Jour Tempo publishes French states; other sources use English or numbers.
COLOR_ALIASES: dict[str, TempoColor] = {
    "bleu": TempoColor.BLUE,
    "blue": TempoColor.BLUE,
    "1": TempoColor.BLUE,
    "blanc": TempoColor.WHITE,
    "white": TempoColor.WHITE,
    "2": TempoColor.WHITE,
    "rouge": TempoColor.RED,
    "red": TempoColor.RED,
    "3": TempoColor.RED,
}


def parse_color(value: object) -> TempoColor | None:
    if value is None:
        return None
    return COLOR_ALIASES.get(str(value).strip().lower())


@dataclass(frozen=True)
class TempoPrices:
    """One price grid (€/kWh TTC) and the date it applies from."""

    valid_from: date
    blue_hc: float
    blue_hp: float
    white_hc: float
    white_hp: float
    red_hc: float
    red_hp: float

    def price(self, color: TempoColor, peak: bool) -> float:
        return {
            (TempoColor.BLUE, False): self.blue_hc,
            (TempoColor.BLUE, True): self.blue_hp,
            (TempoColor.WHITE, False): self.white_hc,
            (TempoColor.WHITE, True): self.white_hp,
            (TempoColor.RED, False): self.red_hc,
            (TempoColor.RED, True): self.red_hp,
        }[(color, peak)]

    def age_days(self, today: date) -> int:
        return (today - self.valid_from).days


# Grid in force since 1 August 2026 (Selectra), same as sensor.electricity_price_now.
TEMPO_PRICES_2026_08 = TempoPrices(
    valid_from=date(2026, 8, 1),
    blue_hc=0.1356,
    blue_hp=0.1654,
    white_hc=0.1536,
    white_hp=0.1921,
    red_hc=0.1615,
    red_hp=0.7295,
)

PRICE_GRID_MAX_AGE_DAYS = 183  # R8: grids usually change in February and August

DAY_START = time(6, 0)
PEAK_END = time(22, 0)


def tempo_day(moment: datetime) -> date:
    """The Tempo day a moment is billed to (06:00 to 06:00)."""
    return (moment - timedelta(hours=6)).date()


def in_red_season(day: date) -> bool:
    return day.month >= 11 or day.month <= 3


def could_be_red(day: date) -> bool:
    return in_red_season(day) and day.weekday() < 5


def estimate_color(day: date) -> TempoColor:
    """Pessimistic guess for an unpublished colour (see module docstring)."""
    return TempoColor.RED if could_be_red(day) else TempoColor.BLUE


@dataclass(frozen=True)
class TempoTariff:
    """Tempo slots from colours keyed by their calendar Tempo day."""

    colors: Mapping[date, TempoColor]
    prices: TempoPrices = TEMPO_PRICES_2026_08
    horizon_days: int = 2  # today and tomorrow

    def color(self, day: date) -> tuple[TempoColor, bool]:
        known = self.colors.get(day)
        if known is not None:
            return known, True
        return estimate_color(day), False

    def slots(self, now: datetime) -> list[PriceSlot]:
        tz = now.tzinfo
        first = tempo_day(now)
        out: list[PriceSlot] = []
        for offset in range(self.horizon_days):
            day = first + timedelta(days=offset)
            color, certain = self.color(day)
            start = datetime.combine(day, DAY_START, tz)
            peak_end = datetime.combine(day, PEAK_END, tz)
            end = datetime.combine(day + timedelta(days=1), DAY_START, tz)
            out.append(
                PriceSlot(start, peak_end, self.prices.price(color, True), True, certain, f"{color} HP")
            )
            out.append(
                PriceSlot(peak_end, end, self.prices.price(color, False), False, certain, f"{color} HC")
            )
        return [s for s in out if s.end > now]

    def warnings(self, now: datetime) -> tuple[Alert, ...]:
        out: list[Alert] = []
        if self.prices.age_days(now.date()) > PRICE_GRID_MAX_AGE_DAYS:
            out.append(Alert.PRICE_GRID_STALE)
        # The 22:00 decision needs tomorrow's colour: say so from 20:00 on.
        tomorrow = tempo_day(now) + timedelta(days=1)
        if now.hour >= 20 and tomorrow not in self.colors and could_be_red(tomorrow):
            out.append(Alert.TEMPO_COLOR_UNKNOWN)
        return tuple(out)


# --- Helpers the rules use, independent of Tempo --------------------------------


def current_slot(slots: list[PriceSlot], now: datetime) -> PriceSlot | None:
    return next((s for s in slots if s.contains(now)), None)


def next_peak_block(slots: list[PriceSlot], now: datetime) -> list[PriceSlot]:
    """The run of peak slots that starts after ``now`` (the next day's HP)."""
    block: list[PriceSlot] = []
    for slot in slots:
        if slot.start < now:
            continue
        if slot.peak:
            block.append(slot)
        elif block:
            break
    return block


def next_offpeak_slot(slots: list[PriceSlot], now: datetime) -> PriceSlot | None:
    return next((s for s in slots if not s.peak and s.end > now), None)


def cheapest_offpeak_price(slots: list[PriceSlot]) -> float | None:
    prices = [s.price for s in slots if not s.peak]
    return min(prices) if prices else None


def grid_charge_pays(charge_price: float, sell_price: float, efficiency: float, wear: float, margin: float) -> bool:
    """R1 in prices: charging at night pays if it beats the peak to come."""
    return charge_price / efficiency + wear + margin < sell_price
