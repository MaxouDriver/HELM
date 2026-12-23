"""The single controller: reads Home Assistant, runs the engine, applies orders.

Only this class talks to the battery and the water heater.
Entities never decide anything: sensors show what the controller computed,
the advisory switch says whether orders are applied or only logged.
"""

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import asdict, fields
from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CALLBACK_TYPE, Context, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.ulid import ulid_now

from .const import (
    BOOL_OPTIONS,
    CONF_BATTERY_CAPACITY,
    CONF_BATTERY_CHARGE_EFFICIENCY,
    CONF_BATTERY_CHARGE_LIMIT,
    CONF_BATTERY_EFFICIENCY,
    CONF_BATTERY_IN,
    CONF_BATTERY_MODE,
    CONF_BATTERY_OUT,
    CONF_BATTERY_SOC,
    CONF_BATTERY_SOC_MAX,
    CONF_BATTERY_SOC_MIN,
    CONF_BOILER_SWITCH,
    CONF_BOILER_TEMP_BOTTOM,
    CONF_BOILER_TEMP_TOP,
    CONF_BOILER_VOLUME,
    CONF_GRID_POWER,
    CONF_HOT_WATER_ALERT_L,
    CONF_NOTIFY,
    CONF_PRICES_VALID_FROM,
    CONF_RADIATORS_ABSORBABLE,
    CONF_RADIATORS_POWER,
    CONF_SOLAR_POWER,
    CONF_SOLAR_RADIATION,
    CONF_TEMPO_AFTER_TOMORROW_RED,
    CONF_TEMPO_TODAY,
    CONF_TEMPO_TOMORROW,
    DEBOUNCE_SECONDS,
    DOMAIN,
    EVENT_DECISION,
    HISTORY_SIZE,
    JOURNAL_SAVE_DELAY,
    JUMP_DELAY_SECONDS,
    LOGGER,
    NUMBER_OPTIONS,
    PRICE_KEYS,
    RADIATORS_POWER_ATTRIBUTE,
    TICK_SECONDS,
)
from .engine import (
    TEMPO_PRICES_2026_08,
    Alert,
    BatteryInput,
    BatteryMode,
    BoilerInput,
    Decision,
    Memory,
    Settings,
    Snapshot,
    TempoColor,
    TempoPrices,
    TempoTariff,
    boiler_load_now,
    decide,
    heating_from_jump,
    hot_water_liters,
    parse_color,
    tempo_day,
)

BAD_STATES = (STATE_UNAVAILABLE, STATE_UNKNOWN, None, "")
FAILURE_ALERT_MINUTES = 15  # R12: say so when no decision for this long

ALERT_TEXT: dict[Alert, str] = {
    Alert.CHARGE_NOT_STARTED: "La charge de nuit de la batterie n'a pas démarré (R7). Vérifier la Zendure.",
    Alert.PRICE_GRID_STALE: "La grille de prix Tempo a plus de six mois (R8) : vérifier les tarifs dans les options.",
    Alert.TEMPO_COLOR_UNKNOWN: "Couleur Tempo de demain inconnue : Helm suppose un jour rouge en semaine d'hiver.",
    Alert.INPUT_MISSING: "Puissance réseau indisponible : Helm décide sans mesure du compteur.",
}


def signal_update(entry_id: str) -> str:
    return f"{DOMAIN}_{entry_id}_update"


def journal_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """The decisions and commands shown by the panel, kept across restarts."""
    return Store(hass, 1, f"{DOMAIN}.journal.{entry_id}")


def _float(value: Any) -> float | None:
    if value in BAD_STATES:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _ratio(value: float | None, default: float) -> float:
    """Efficiencies come in % from the Zendure integration."""
    if value is None or value <= 0:
        return default
    return value / 100 if value > 1.5 else value


class Controller:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.cfg: dict[str, Any] = dict(entry.data)
        self.opts: dict[str, Any] = dict(entry.options)
        self.memory = Memory()
        self.decision: Decision | None = None
        self.snapshot: Snapshot | None = None
        self.decided_at: datetime | None = None
        self.advisory = True  # restored by the advisory switch
        self.history: deque[dict[str, Any]] = deque(maxlen=HISTORY_SIZE)
        self.actions: deque[dict[str, Any]] = deque(maxlen=HISTORY_SIZE)
        self.hot_water: float | None = None
        self.error: str | None = None
        self._failing_since: datetime | None = None
        self._alerts: set[str] = set()
        self._boiler_heating: bool | None = None
        self._boiler_power: float | None = None
        self._unsubs: list[CALLBACK_TYPE] = []
        self._cancel_jump: CALLBACK_TYPE | None = None
        self._lock = asyncio.Lock()
        self._store = journal_store(hass, entry.entry_id)
        self._journal_dirty = False
        # Writes carry a parent context, as automations' do: a manual-mode
        # tracker takes a write without parent for a person.
        self._parent_id = ulid_now()
        self._debouncer = Debouncer(
            hass, LOGGER, cooldown=DEBOUNCE_SECONDS, immediate=False, function=self.async_run
        )

    # --- Settings and tariff --------------------------------------------------

    def settings(self) -> Settings:
        known = {f.name for f in fields(Settings)}
        values: dict[str, Any] = {}
        for key in (*NUMBER_OPTIONS, *BOOL_OPTIONS):
            if key in self.opts and key in known:
                values[key] = self.opts[key]
        return Settings(**values)

    def prices(self) -> TempoPrices:
        if not all(k in self.opts for k in PRICE_KEYS):
            return TEMPO_PRICES_2026_08
        return TempoPrices(
            valid_from=date.fromisoformat(self.opts.get(CONF_PRICES_VALID_FROM, "2026-08-01")),
            **{k: float(self.opts[k]) for k in PRICE_KEYS},
        )

    def tariff(self, now: datetime) -> TempoTariff:
        colors: dict[date, TempoColor] = {}
        today = tempo_day(now)
        for key, offset in ((CONF_TEMPO_TODAY, 0), (CONF_TEMPO_TOMORROW, 1)):
            state = self._state(key)
            color = parse_color(state.state) if state else None
            if color is None:
                continue
            day = today + timedelta(days=offset)
            raw = state.attributes.get("date")
            if raw:
                try:
                    day = date.fromisoformat(str(raw)[:10])
                except ValueError:
                    pass
            colors[day] = color
        after = self._state(CONF_TEMPO_AFTER_TOMORROW_RED)
        if after is not None and after.state == STATE_ON:
            colors.setdefault(today + timedelta(days=2), TempoColor.RED)
        return TempoTariff(colors, self.prices())

    # --- Reading Home Assistant ----------------------------------------------

    def _state(self, key: str):
        entity_id = self.cfg.get(key)
        return self.hass.states.get(entity_id) if entity_id else None

    def _value(self, key: str) -> float | None:
        state = self._state(key)
        return _float(state.state) if state else None

    def _on(self, key: str) -> bool | None:
        state = self._state(key)
        if state is None or state.state in BAD_STATES:
            return None
        return state.state == STATE_ON

    def _radiators_power(self) -> float:
        state = self._state(CONF_RADIATORS_POWER)
        if state is None:
            return 0.0
        if RADIATORS_POWER_ATTRIBUTE in state.attributes:
            # Radiator Orchestrator's budget sensor: its state is the budget, not a draw.
            return _float(state.attributes.get(RADIATORS_POWER_ATTRIBUTE)) or 0.0
        return _float(state.state) or 0.0

    def _house_load(self) -> float | None:
        """Grid power without the battery: the Zendure follows the meter and
        would hide the water heater's jump from the grid power alone."""
        grid = self._value(CONF_GRID_POWER)
        if grid is None:
            return None
        return grid - ((self._value(CONF_BATTERY_IN) or 0.0) - (self._value(CONF_BATTERY_OUT) or 0.0))

    def build_snapshot(self, now: datetime) -> Snapshot:
        settings = self.settings()
        battery_in = self._value(CONF_BATTERY_IN) or 0.0
        battery_out = self._value(CONF_BATTERY_OUT) or 0.0
        mode_state = self._state(CONF_BATTERY_MODE)
        try:
            mode = BatteryMode(mode_state.state) if mode_state else None
        except ValueError:
            mode = None
        soc = self._value(CONF_BATTERY_SOC)
        if soc is None:
            raise ValueError("battery state of charge unavailable")
        battery = BatteryInput(
            soc=soc,
            power=battery_in - battery_out,
            usable_capacity_kwh=self._value(CONF_BATTERY_CAPACITY) or 2.28,
            round_trip_efficiency=_ratio(self._value(CONF_BATTERY_EFFICIENCY), 0.792),
            charge_efficiency=_ratio(self._value(CONF_BATTERY_CHARGE_EFFICIENCY), 0.921),
            mode=mode,
        )
        boiler = None
        relay = self._on(CONF_BOILER_SWITCH)
        if relay is not None:
            boiler = BoilerInput(
                relay_on=relay,
                heating=self._boiler_heating if relay else None,
                power=self._boiler_power or settings.boiler_power,
                temp_top=self._value(CONF_BOILER_TEMP_TOP),
                temp_bottom=self._value(CONF_BOILER_TEMP_BOTTOM),
            )
        return Snapshot(
            now=now,
            battery=battery,
            grid_power=self._value(CONF_GRID_POWER),
            solar_power=self._value(CONF_SOLAR_POWER),
            boiler=boiler,
            radiators_power=self._radiators_power(),
            radiators_absorbable=self._value(CONF_RADIATORS_ABSORBABLE) or 0.0,
            solar_radiation=self._value(CONF_SOLAR_RADIATION),
        )

    # --- Lifecycle -------------------------------------------------------------

    async def async_start(self) -> None:
        try:
            saved = await self._store.async_load() or {}
        except Exception as err:  # noqa: BLE001 - an unreadable log must not stop Helm
            LOGGER.warning("Helm could not read its decision log: %s", err)
            saved = {}
        self.history.extend(saved.get("history", []))
        self.actions.extend(saved.get("actions", []))
        watched = [v for k, v in self.cfg.items() if isinstance(v, str) and "." in v and k != CONF_NOTIFY]
        self._unsubs.append(async_track_state_change_event(self.hass, watched, self._on_input_change))
        if boiler := self.cfg.get(CONF_BOILER_SWITCH):
            self._unsubs.append(async_track_state_change_event(self.hass, [boiler], self._on_boiler_relay))
        self._unsubs.append(
            async_track_time_interval(self.hass, self._on_tick, timedelta(seconds=TICK_SECONDS))
        )
        self._unsubs.append(async_at_started(self.hass, self._on_started))

    async def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        if self._cancel_jump:
            self._cancel_jump()
            self._cancel_jump = None
        self._debouncer.async_cancel()
        if self._journal_dirty:
            await self._store.async_save(self._journal())

    def _journal(self) -> dict[str, Any]:
        self._journal_dirty = False
        return {"history": list(self.history), "actions": list(self.actions)}

    @callback
    def _save_journal(self) -> None:
        # Home Assistant also writes what is pending when it stops.
        self._journal_dirty = True
        self._store.async_delay_save(self._journal, JOURNAL_SAVE_DELAY)

    async def _on_started(self, _hass: HomeAssistant) -> None:
        await self.async_run()

    async def _on_tick(self, _now: datetime) -> None:
        await self.async_run()

    @callback
    def _on_input_change(self, _event: Event[EventStateChangedData]) -> None:
        self.hass.async_create_task(self._debouncer.async_call())

    @callback
    def _on_boiler_relay(self, event: Event[EventStateChangedData]) -> None:
        """Measure the water heater from the grid jump when its contactor closes."""
        old, new = event.data["old_state"], event.data["new_state"]
        if self._cancel_jump:
            self._cancel_jump()
            self._cancel_jump = None
        if new is None or new.state != STATE_ON or (old is not None and old.state == STATE_ON):
            self._boiler_heating = None
            return
        before = self._house_load()
        if before is None:
            return

        @callback
        def _measure(_now: datetime) -> None:
            self._cancel_jump = None
            after = self._house_load()
            if after is None or self._on(CONF_BOILER_SWITCH) is not True:
                return
            expected = self.settings().boiler_power
            heating, jump = heating_from_jump(before, after, expected)
            self._boiler_heating = heating
            if heating and 0.5 * expected <= jump <= 2 * expected:
                self._boiler_power = jump
            LOGGER.debug("Water heater relay closed: jump %.0f W, heating=%s", jump, heating)

        self._cancel_jump = async_call_later(self.hass, JUMP_DELAY_SECONDS, _measure)

    async def async_set_advisory(self, advisory: bool) -> None:
        changed = advisory != self.advisory
        self.advisory = advisory
        if changed and self.decision is not None:
            await self.async_run()

    # --- One decision ----------------------------------------------------------

    async def async_run(self) -> None:
        # The minute tick and the input debouncer must not interleave: each run
        # reads and writes the engine memory.
        async with self._lock:
            await self._async_run()

    async def _async_run(self) -> None:
        now = dt_util.now()
        try:
            snap = self.build_snapshot(now)
            decision = decide(snap, self.tariff(now), self.settings(), self.memory)
        except Exception as err:  # noqa: BLE001 - keep the last decision, report
            LOGGER.warning("Helm could not decide: %s", err)
            self.error = str(err)
            self._failing_since = self._failing_since or now
            if now - self._failing_since >= timedelta(minutes=FAILURE_ALERT_MINUTES):
                persistent_notification.async_create(
                    self.hass,
                    f"Helm ne décide plus depuis {self._failing_since:%H:%M} : {err}",
                    title="Helm",
                    notification_id=f"{DOMAIN}_failing",
                )
            async_dispatcher_send(self.hass, signal_update(self.entry.entry_id))
            return
        if self._failing_since is not None:
            persistent_notification.async_dismiss(self.hass, f"{DOMAIN}_failing")
        self.error = None
        self._failing_since = None
        previous = self.decision
        self.snapshot, self.decision, self.memory, self.decided_at = snap, decision, decision.memory, now
        if snap.boiler is not None:
            self.hot_water = hot_water_liters(
                float(self.opts.get(CONF_BOILER_VOLUME, 50)), snap.boiler.temp_top, snap.boiler.temp_bottom
            )
        self._record(previous, decision, now)
        await self._handle_alerts(decision)
        if not self.advisory:
            await self._apply(decision)
        async_dispatcher_send(self.hass, signal_update(self.entry.entry_id))

    def _record(self, previous: Decision | None, d: Decision, now: datetime) -> None:
        def key(x: Decision) -> tuple:
            return (x.battery.mode, x.battery.rule, x.boiler.on)

        if previous is not None and key(previous) == key(d):
            return
        entry = {
            "time": now.isoformat(timespec="seconds"),
            "battery": d.battery.mode.value,
            "rule": d.battery.rule.value,
            "reason": d.battery.reason,
            "water_heater": d.boiler.on,
            "water_heater_reason": d.boiler.reason,
            "soc": d.details.get("soc"),
            "grid_power": d.details.get("grid_power"),
            "slot": d.details.get("slot"),
            "advisory": self.advisory,
        }
        same = ("battery", "rule", "water_heater", "advisory")
        restarted = previous is None and self.history
        if not (restarted and all(self.history[0].get(k) == entry[k] for k in same)):
            # A restart that changes nothing is not a new decision.
            self.history.appendleft(entry)
            self._save_journal()
        self.hass.bus.async_fire(EVENT_DECISION, entry)
        LOGGER.info(
            "Helm%s: battery %s (%s: %s), water heater %s",
            " [advisory]" if self.advisory else "",
            entry["battery"],
            entry["rule"],
            entry["reason"],
            entry["water_heater"],
        )

    async def _handle_alerts(self, d: Decision) -> None:
        current = {a.value for a in d.alerts}
        if self.advisory:
            # The old automations drive the battery: a charge Helm only advises
            # is not expected to start.
            current.discard(Alert.CHARGE_NOT_STARTED.value)
        for alert in current - self._alerts:
            text = ALERT_TEXT.get(Alert(alert), alert)
            persistent_notification.async_create(
                self.hass, text, title="Helm", notification_id=f"{DOMAIN}_{alert}"
            )
            if service := self.cfg.get(CONF_NOTIFY):
                domain, _, name = service.partition(".")
                try:
                    await self.hass.services.async_call(
                        domain, name, {"title": "Helm", "message": text}, blocking=False
                    )
                except Exception as err:  # noqa: BLE001
                    LOGGER.warning("Helm could not notify via %s: %s", service, err)
        for alert in self._alerts - current:
            persistent_notification.async_dismiss(self.hass, f"{DOMAIN}_{alert}")
        self._alerts = current

    # --- Applying orders ---------------------------------------------------------

    async def _call(self, domain: str, service: str, entity_id: str, **data: Any) -> None:
        try:
            await self.hass.services.async_call(
                domain,
                service,
                {"entity_id": entity_id, **data},
                blocking=True,
                context=Context(parent_id=self._parent_id),
            )
            self.actions.appendleft(
                {"time": dt_util.now().isoformat(timespec="seconds"), "call": f"{domain}.{service}",
                 "entity_id": entity_id, **data}
            )
            self._save_journal()
        except Exception as err:  # noqa: BLE001 - one failed write must not stop the others
            LOGGER.warning("Helm could not call %s.%s on %s: %s", domain, service, entity_id, err)

    async def _set_number(self, key: str, value: float | None) -> None:
        state = self._state(key)
        if value is None or state is None or state.state in BAD_STATES:
            return
        if _float(state.state) != float(value):
            await self._call("number", "set_value", state.entity_id, value=value)

    async def _set_switch(self, key: str, on: bool | None) -> None:
        current = self._on(key)
        if on is None or current is None or current == on:
            return
        await self._call("switch", "turn_on" if on else "turn_off", self.cfg[key])

    async def _apply(self, d: Decision) -> None:
        order = d.battery
        await self._set_number(CONF_BATTERY_SOC_MIN, order.soc_min)
        await self._set_number(CONF_BATTERY_SOC_MAX, order.soc_max)
        await self._set_number(CONF_BATTERY_CHARGE_LIMIT, order.charge_power)
        mode = self._state(CONF_BATTERY_MODE)
        if mode is not None and mode.state not in BAD_STATES and mode.state != order.mode.value:
            await self._call("select", "select_option", mode.entity_id, option=order.mode.value)
        await self._set_switch(CONF_BOILER_SWITCH, d.boiler.on)

    # --- For entities and diagnostics ------------------------------------------------

    @property
    def hot_water_alert(self) -> bool | None:
        if self.hot_water is None:
            return None
        return self.hot_water < float(self.opts.get(CONF_HOT_WATER_ALERT_L, 50))

    def insights(self) -> dict[str, Any]:
        """Everything the panel shows, except the curves (it reads the recorder)."""
        now = dt_util.now()
        settings = self.settings()
        snap, d = self.snapshot, self.decision
        advisory_switch = er.async_get(self.hass).async_get_entity_id(
            "switch", DOMAIN, f"{self.entry.entry_id}_advisory_mode"
        )
        after = self._state(CONF_TEMPO_AFTER_TOMORROW_RED)
        radiators = self._state(CONF_RADIATORS_POWER)
        # The state of Orchestrator's budget sensor is not a draw: no curve then.
        budget_sensor = radiators is not None and RADIATORS_POWER_ATTRIBUTE in radiators.attributes
        out: dict[str, Any] = {
            "now": now.isoformat(),
            "decided_at": self.decided_at.isoformat() if self.decided_at else None,
            "advisory": self.advisory,
            "advisory_switch": advisory_switch,
            "error": self.error,
            "red_in_two_days": after is not None and after.state == STATE_ON,
            "tariff": [
                {
                    "start": slot.start.isoformat(),
                    "end": slot.end.isoformat(),
                    "price": slot.price,
                    "peak": slot.peak,
                    "certain": slot.certain,
                    "color": slot.label.split(" ")[0],
                }
                for slot in self.tariff(now).slots(now)
            ],
            "entities": {
                "grid": self.cfg.get(CONF_GRID_POWER),
                "solar": self.cfg.get(CONF_SOLAR_POWER),
                "soc": self.cfg.get(CONF_BATTERY_SOC),
                "radiators": None if budget_sensor else self.cfg.get(CONF_RADIATORS_POWER),
                "boiler": self.cfg.get(CONF_BOILER_SWITCH),
            },
            "history": list(self.history),
            "actions": [
                {**a, "name": state.name if (state := self.hass.states.get(a["entity_id"])) else a["entity_id"]}
                for a in self.actions
            ],
            "decision": None,
        }
        if snap is None or d is None:
            return out
        start = d.battery.charge_start
        out["decision"] = {
            "battery": {
                "mode": d.battery.mode.value,
                "rule": d.battery.rule.value,
                "reason": d.battery.reason,
                "charge_start": start.isoformat() if start else None,
                "soc": snap.battery.soc,
                "power": snap.battery.power,
                "soc_min": d.battery.soc_min,
                "soc_max": d.battery.soc_max,
                "current_mode": snap.battery.mode.value if snap.battery.mode else None,
            },
            "boiler": {
                "configured": snap.boiler is not None,
                "on": d.boiler.on,
                "reason": d.boiler.reason,
                "relay_on": snap.boiler.relay_on if snap.boiler else None,
                "heating": snap.boiler.heating if snap.boiler else None,
                "power": boiler_load_now(snap, settings),
                "hot_water": self.hot_water,
            },
            "grid": snap.grid_power,
            "solar": snap.solar_power,
            "radiators": snap.radiators_power,
            "allocation": asdict(d.allocation),
            "alerts": [a.value for a in d.alerts],
        }
        return out

    def memory_dict(self) -> dict[str, Any]:
        return {f.name: getattr(self.memory, f.name) for f in fields(Memory)}
