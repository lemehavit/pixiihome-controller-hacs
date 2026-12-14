"""Price-controlled heating: air-to-air heat pump or district heating.

Every minute the controller compares what one kWh of heat costs from the heat
pump (electricity price / COP at the outdoor temperature) with district
heating, and sets the heat pump's climate entity and the district-heating
schedule select (for example Netatmo) accordingly. Nothing here talks to the
Pixii Gateway.

Two switches: *Price-controlled heating* computes, shows and logs; *Let
heating control act* also sends the commands. With only the first on, the
controller runs in shadow mode and logs what it would have done.

Every action is written to the logbook with who did it and why, sharing the
context with the service call so the entity's own logbook line says the same.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .activity import log_activity
from .const import DOMAIN
from .control.heating import (
    CONF_HEATING,
    AcCommand,
    HeatingConfig,
    HeatingDecision,
    HeatingInputs,
    HeatingSettings,
    SlotCost,
    break_even_spot,
    decide,
    slot_costs,
    source_blocks,
)
from .control.load_balancing import CONF_LOAD_BALANCING, LoadBalancingConfig
from .control.price_optimization import normalize_price_series

if TYPE_CHECKING:
    from .runtime import RuntimeData

HEATING_STATUS = "heating_status"
TICK_SECONDS = 60
FORECAST_REFRESH_SECONDS = 1800
RECENT_ACTIONS = 20
# A state change this long after our own command is someone else's.
OWN_COMMAND_GRACE_SECONDS = 20
UNAVAILABLE = {"unknown", "unavailable", ""}
# Phase current a starting heat pump may add (FH35 runs at most ~9.6 A).
AC_START_HEADROOM_A = 7.0
LOAD_HOLD = timedelta(minutes=15)
OBSERVER_MAX_AGE_SECONDS = 30
# Netatmo goes unavailable for a few minutes every hour; only a longer gap is logged.
UNAVAILABLE_LOG_MINUTES = 15
# How long a sent schedule change may take to show on the select.
SCHEDULE_APPLY_SECONDS = 300


@dataclass(frozen=True)
class _Price:
    start: datetime
    end: datetime
    price_sek_per_kwh: float
    battery: bool = False


class HeatingController:
    """Decide every minute; act only when something has to change."""

    def __init__(
        self,
        runtime: RuntimeData,
        *,
        clock_fn: Callable[[], datetime] | None = None,
        monotonic: Callable[[], float] | None = None,
    ) -> None:
        self.runtime = runtime
        self.clock = clock_fn or (lambda: datetime.now(UTC))
        self.monotonic = monotonic or time.monotonic
        self.status = "disabled"
        self.reason: str | None = None
        self.decision: HeatingDecision | None = None
        self.slots: list[SlotCost] = []
        self.outdoor_c: float | None = None
        self.indoor_c: float | None = None
        self.recent: list[dict[str, str]] = []
        # Durable state.
        self.pump_on = False
        self.season_heating = True
        self.summer = False
        self.ac_sent: dict[str, Any] | None = None
        self.schedule_sent: dict[str, Any] | None = None
        self.ac_switched_at: datetime | None = None
        self.ac_override_until: datetime | None = None
        self.load_hold_until: datetime | None = None
        self.headroom_a: float | None = None
        self.schedule_override_until: datetime | None = None
        # Transient.
        self._forecast: list[tuple[datetime, float]] = []
        self._forecast_at: float | None = None
        self._price_cache: tuple[Any, tuple[Any, ...]] | None = None
        self._last_logged: dict[str, str] = {}
        self._unavailable_since: dict[str, datetime] = {}
        self._store: Store[dict[str, Any]] | None = None
        self._task: asyncio.Task[None] | None = None
        self._wake = asyncio.Event()
        self._listeners: list[Callable[[], None]] = []

    # ----- configuration and lifecycle -------------------------------------------------

    @property
    def config(self) -> HeatingConfig:
        entry = self.runtime.entry
        try:
            return HeatingConfig.from_mapping(
                None if entry is None else entry.options.get(CONF_HEATING)
            )
        except (TypeError, ValueError):
            return HeatingConfig()

    def _setting(self, key: str) -> Any:
        try:
            return self.runtime.operational_settings.get(key)
        except (AttributeError, KeyError):
            return None

    @property
    def settings(self) -> HeatingSettings:
        return HeatingSettings.from_getter(self._setting)

    @property
    def enabled(self) -> bool:
        return self._setting("heating_control_enabled") is True

    @property
    def live(self) -> bool:
        return self._setting("heating_live_control") is True

    def add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(listener)

        def remove() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return remove

    def _notify(self) -> None:
        for listener in tuple(self._listeners):
            try:
                listener()
            except Exception:  # noqa: BLE001 - presentation must not stop control
                continue

    def request_tick(self) -> None:
        self._wake.set()

    async def start(self) -> None:
        entry = self.runtime.entry
        if entry is not None and self._store is None:
            store: Store[dict[str, Any]] = Store(
                self.runtime.hass, 1, f"{DOMAIN}.{entry.entry_id}.heating"
            )
            self._store = store
            try:
                saved = await store.async_load()
            except Exception:  # noqa: BLE001 - a broken file only forgets history
                saved = None
            if isinstance(saved, Mapping):
                self._restore(saved)
        if self._task is None:
            self._task = self.runtime.hass.async_create_background_task(
                self._run(), "pixiihome_controller heating"
            )

    def _restore(self, saved: Mapping[str, Any]) -> None:
        self.pump_on = saved.get("pump_on") is True
        self.season_heating = saved.get("season_heating") is not False
        self.summer = saved.get("summer") is True
        for key in ("ac_sent", "schedule_sent"):
            value = saved.get(key)
            if isinstance(value, Mapping):
                setattr(self, key, dict(value))
        for key in ("ac_switched_at", "ac_override_until", "schedule_override_until"):
            value = saved.get(key)
            if isinstance(value, str):
                try:
                    setattr(self, key, datetime.fromisoformat(value))
                except ValueError:
                    continue

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _save(self) -> None:
        if self._store is None:
            return

        def iso(value: datetime | None) -> str | None:
            return None if value is None else value.isoformat()

        try:
            await self._store.async_save({
                "pump_on": self.pump_on,
                "season_heating": self.season_heating,
                "summer": self.summer,
                "ac_sent": self.ac_sent,
                "schedule_sent": self.schedule_sent,
                "ac_switched_at": iso(self.ac_switched_at),
                "ac_override_until": iso(self.ac_override_until),
                "schedule_override_until": iso(self.schedule_override_until),
            })
        except Exception:  # noqa: BLE001 - losing history only resets hysteresis
            return

    async def _run(self) -> None:
        while True:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception as error:  # noqa: BLE001 - one bad pass must not stop control
                self.status, self.reason = "error", str(error) or type(error).__name__
                self._log_once("error", "Värmestyrningen misslyckades",
                               f"Vem: Värmestyrning. Varför: {self.reason}")
            self._notify()
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=TICK_SECONDS)
            except TimeoutError:
                pass

    # ----- reading Home Assistant -------------------------------------------------------

    def _state(self, entity_id: str) -> Any:
        return self.runtime.hass.states.get(entity_id) if entity_id else None

    def _number(self, entity_id: str, attribute: str | None = None) -> float | None:
        state = self._state(entity_id)
        if state is None:
            return None
        raw = state.state if attribute is None else state.attributes.get(attribute)
        try:
            value = float(raw)
        except (TypeError, ValueError):
            return None
        return value if value == value and abs(value) != float("inf") else None

    def _outdoor_now(self, config: HeatingConfig) -> float | None:
        entity = config.outdoor_temperature_entity or config.weather_entity
        if not entity:
            return None
        if entity.startswith("weather."):
            return self._number(entity, "temperature")
        return self._number(entity)

    async def _refresh_forecast(self, config: HeatingConfig) -> None:
        if not config.weather_entity:
            self._forecast = []
            return
        now = self.monotonic()
        if self._forecast_at is not None and now - self._forecast_at < FORECAST_REFRESH_SECONDS:
            return
        self._forecast_at = now
        try:
            response = await self.runtime.hass.services.async_call(
                "weather", "get_forecasts",
                {"entity_id": config.weather_entity, "type": "hourly"},
                blocking=True, return_response=True,
            )
        except Exception:  # noqa: BLE001 - without a forecast the current temperature is used
            self._forecast = []
            return
        items = []
        if isinstance(response, Mapping):
            block = response.get(config.weather_entity)
            if isinstance(block, Mapping):
                items = block.get("forecast") or []
        points: list[tuple[datetime, float]] = []
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, Mapping):
                continue
            when = dt_util.parse_datetime(str(item.get("datetime", "")))
            temp = item.get("temperature")
            if when is None or isinstance(temp, bool) or not isinstance(temp, (int, float)):
                continue
            points.append((dt_util.as_utc(when), float(temp)))
        self._forecast = sorted(points)

    def outdoor_at(self, when: datetime) -> float:
        """Forecast outdoor temperature at a time; the current value when unknown."""
        current = self.outdoor_c if self.outdoor_c is not None else 0.0
        points = self._forecast
        if not points or when <= points[0][0]:
            if points and (points[0][0] - when) > timedelta(hours=1):
                return current
            return current if not points else (
                current if when <= self.clock() else points[0][1]
            )
        for (t1, v1), (t2, v2) in zip(points, points[1:], strict=False):
            if t1 <= when <= t2:
                span = (t2 - t1).total_seconds()
                return v1 if span <= 0 else v1 + (v2 - v1) * (when - t1).total_seconds() / span
        return points[-1][1]

    def _prices(self, config: HeatingConfig) -> tuple[Any, ...]:
        """The heating's own price entity, else the one price optimization uses."""
        if not config.price_entity:
            forecast = getattr(self.runtime, "energy_forecast", None)
            try:
                return () if forecast is None else tuple(forecast.price_intervals())
            except Exception:  # noqa: BLE001 - no prices only means no price decision
                return ()
        state = self._state(config.price_entity)
        if state is None or state.state in UNAVAILABLE:
            return ()
        key = (config.price_entity, getattr(state, "last_updated", None))
        if self._price_cache is not None and self._price_cache[0] == key:
            return self._price_cache[1]
        try:
            series = normalize_price_series(
                state.attributes, state.attributes.get("unit_of_measurement")
            )
        except ValueError:
            return ()
        intervals = tuple(series.intervals)
        self._price_cache = (key, intervals)
        return intervals

    def _battery_discharges(self) -> list[tuple[datetime, datetime, float]]:
        """Planned or written price-optimization discharges with their charge price."""
        controller = getattr(self.runtime, "price_optimization_controller", None)
        if controller is None:
            return []
        actions = list(getattr(controller, "created_actions", {}).values())
        plan = getattr(controller, "plan", None)
        if plan is not None:
            actions.extend(getattr(plan, "actions", ()))
        result = []
        for action in actions:
            if getattr(getattr(action, "direction", None), "value", None) != "discharge":
                continue
            reference = getattr(action, "reference_price_sek_per_kwh", None)
            if isinstance(reference, bool) or not isinstance(reference, (int, float)):
                continue
            result.append((action.start, action.end, float(reference)))
        return result

    def _with_battery(self, prices: Sequence[Any]) -> list[Any]:
        """During a planned battery discharge, value electricity at its charge price."""
        if self._setting("heating_battery_aware") is not True:
            return list(prices)
        discharges = self._battery_discharges()
        if not discharges:
            return list(prices)
        result: list[Any] = []
        for interval in prices:
            price = getattr(interval, "price_sek_per_kwh", None)
            covering = [
                ref for start, end, ref in discharges
                if start <= interval.start and interval.end <= end
            ]
            if covering and isinstance(price, (int, float)) and min(covering) < price:
                result.append(_Price(interval.start, interval.end, min(covering), True))
            else:
                result.append(interval)
        return result

    def _phase_headroom(self) -> float | None:
        """Smallest margin to the main fuse on any phase, or None when unknown."""
        observer = getattr(self.runtime, "load_balancing_observer", None)
        samples = tuple(getattr(observer, "samples", ()) or ())
        if observer is None or not samples:
            return None
        try:
            observed = datetime.fromisoformat(observer.snapshot.get("observed_at"))
            if (self.clock() - observed).total_seconds() > OBSERVER_MAX_AGE_SECONDS:
                return None
        except (AttributeError, TypeError, ValueError):
            return None
        entry = self.runtime.entry
        try:
            balancing = LoadBalancingConfig.from_mapping(
                None if entry is None else entry.options.get(CONF_LOAD_BALANCING)
            )
            fuses = list(balancing.fuses)
            margin = balancing.margin_a
        except (TypeError, ValueError, AttributeError):
            return None
        rooms = [
            fuses[min(index, len(fuses) - 1)] - margin - abs(sample.current_a)
            for index, sample in enumerate(samples)
        ]
        return min(rooms) if rooms else None

    def _load_limited(self, command: AcCommand, mode_now: str, now: datetime) -> str | None:
        """Why the heat pump must stay off or go off for the main fuse, else None."""
        if self._setting("heating_load_balancing_enabled") is not True:
            self.headroom_a, self.load_hold_until = None, None
            return None
        self.headroom_a = headroom = self._phase_headroom()
        if self.load_hold_until is not None and now < self.load_hold_until:
            return (
                f"lastbalansering: pausad till {dt_util.as_local(self.load_hold_until):%H:%M} "
                "efter hög fasström"
            )
        self.load_hold_until = None
        if headroom is None or command.mode != "heat":
            return None
        if mode_now == "heat" and headroom < 0:
            self.load_hold_until = now + LOAD_HOLD
            return f"lastbalansering: fasströmmen ligger {-headroom:.1f} A över säkringens marginal"
        if mode_now != "heat" and headroom < AC_START_HEADROOM_A:
            return (
                f"lastbalansering: bara {headroom:.1f} A kvar till säkringen, "
                f"pumpen behöver {AC_START_HEADROOM_A:g} A"
            )
        return None

    # ----- logging ---------------------------------------------------------------------

    def _remember(self, message: str) -> None:
        self.recent.append({"at": self.clock().isoformat(), "action": message})
        del self.recent[:-RECENT_ACTIONS]

    def _log_once(self, key: str, message: str, cause: str) -> None:
        """Log a state (not an action) only when it changes."""
        if self._last_logged.get(key) == message:
            return
        self._last_logged[key] = message
        log_activity(self.runtime, HEATING_STATUS, message, cause)

    async def _call(
        self, domain: str, service: str, data: dict[str, Any], message: str, cause: str
    ) -> Any:
        from homeassistant.core import Context

        context = Context()
        log_activity(self.runtime, HEATING_STATUS, message, cause, context=context)
        self._remember(message)
        await self.runtime.hass.services.async_call(
            domain, service, data, blocking=True, context=context
        )
        return context

    # ----- control ---------------------------------------------------------------------

    async def tick(self) -> None:
        if not self.enabled:
            if self.status != "disabled":
                self._log_once("status", "Värmestyrningen är avstängd",
                               "Vem: du. Varför: brytaren Prisstyrd värme är av")
            self.status, self.reason, self.decision = "disabled", None, None
            return
        config = self.config
        if not config.configured:
            self.status, self.reason = "not_configured", "heating_not_configured"
            return
        settings = self.settings
        now = self.clock()
        self.outdoor_c = self._outdoor_now(config)
        await self._refresh_forecast(config)
        if self.outdoor_c is None and self._forecast:
            self.outdoor_c = self.outdoor_at(now)
        if self.outdoor_c is None:
            self.status, self.reason = "waiting", "outdoor_temperature_unavailable"
            self._log_once("status", "Värmestyrningen väntar på utetemperatur",
                           "Vem: Värmestyrning. Varför: ingen utetemperatur att räkna COP på")
            return
        self.indoor_c = self._number(config.indoor_temperature_entity)
        try:
            curve = config.curve
        except ValueError:
            self.status, self.reason = "not_configured", "invalid_cop_curve"
            return
        self.slots = slot_costs(
            self._with_battery(self._prices(config)), self.outdoor_at, curve, settings,
            includes_vat=config.price_includes_vat, now=now,
        )
        schedule_state = self._state(config.schedule_entity)
        schedule_now = (
            None if schedule_state is None or schedule_state.state in UNAVAILABLE
            else schedule_state.state
        )
        ac_state = self._state(config.ac_entity)
        ac_mode = None if ac_state is None or ac_state.state in UNAVAILABLE else ac_state.state
        decision = decide(config, settings, HeatingInputs(
            now_local=dt_util.as_local(now),
            indoor_c=self.indoor_c,
            outdoor_c=self.outdoor_c,
            slots=self.slots,
            schedule_now=schedule_now,
            ac_mode_now=ac_mode,
            pump_on_before=self.pump_on,
            season_heating_before=self.season_heating,
            summer_before=self.summer,
        ))
        self.decision = decision
        changed = (
            decision.pump_cheaper != self.pump_on
            or decision.season_heating != self.season_heating
            or decision.summer != self.summer
        )
        self.pump_on = decision.pump_cheaper
        self.season_heating = decision.season_heating
        self.summer = decision.summer
        if decision.current is None:
            self._log_once("price", "Värmestyrningen saknar elpris",
                           "Vem: Värmestyrning. Varför: inget elpris för nu; "
                           "behåller senaste val av värmekälla")
        else:
            self._last_logged.pop("price", None)
        acted = False
        if config.schedule_entity:
            acted |= await self._apply_schedule(config, settings, decision, schedule_now, now)
        acted |= await self._apply_ac(config, settings, decision, ac_state, now)
        self.status = "active" if self.live else "shadow"
        if self.status == "active" and (
            (self.ac_override_until is not None and now < self.ac_override_until)
            or (self.schedule_override_until is not None and now < self.schedule_override_until)
        ):
            self.status = "override"
        self.reason = decision.ac_reason
        if changed or acted:
            await self._save()

    def _who(self) -> str:
        return "Värmestyrning" if self.live else "Värmestyrning (skuggläge)"

    async def _apply_schedule(
        self, config: HeatingConfig, settings: HeatingSettings, decision: HeatingDecision,
        schedule_now: str | None, now: datetime,
    ) -> bool:
        wanted = decision.schedule
        if wanted is None:
            return False
        cause = f"Vem: {self._who()}. Varför: {decision.schedule_reason}"
        if schedule_now is None:
            if self._unavailable_long("schedule", now):
                self._log_once("schedule_wait", f"Väntar på {config.schedule_entity}",
                               "Vem: Värmestyrning. Varför: schemat har varit otillgängligt "
                               f"i över {UNAVAILABLE_LOG_MINUTES} min")
            return False
        self._unavailable_since.pop("schedule", None)
        self._last_logged.pop("schedule_wait", None)
        state = self._state(config.schedule_entity)
        options = list(getattr(state, "attributes", {}).get("options") or [])
        if options and wanted not in options:
            self._log_once("schedule_missing", f"Schemat {wanted} finns inte",
                           f"Vem: Värmestyrning. Varför: {config.schedule_entity} har {options}")
            return False
        if not self.live:
            if schedule_now != wanted:
                self._log_once("shadow_schedule",
                               f"Skuggläge: skulle byta värmeschema till {wanted}", cause)
            else:
                self._last_logged.pop("shadow_schedule", None)
            return False
        sent = self.schedule_sent
        # Netatmo applies a schedule change through its cloud a minute or two later.
        if (
            sent is not None and sent.get("own") is True and sent.get("option") == wanted
            and schedule_now != wanted and self._sent_within(sent, now, SCHEDULE_APPLY_SECONDS)
        ):
            return False
        # Someone else changed the schedule after us: leave it for a while.
        if (
            sent is not None and schedule_now != sent.get("option")
            and self._changed_by_other(state, sent)
            and self.schedule_override_until is None
        ):
            self.schedule_override_until = now + timedelta(hours=settings.manual_override_hours)
            self.schedule_sent = None
            self._log_once("schedule_override",
                           f"Värmeschemat ändrat till {schedule_now} av någon annan",
                           "Vem: någon annan. Varför: okänt; värmestyrningen rör inte schemat "
                           f"förrän {dt_util.as_local(self.schedule_override_until):%H:%M}")
            return True
        if self.schedule_override_until is not None:
            if now < self.schedule_override_until and not decision.schedule_guard:
                return False
            self.schedule_override_until = None
            self._last_logged.pop("schedule_override", None)
        if schedule_now == wanted:
            if sent is None or sent.get("option") != wanted:
                self.schedule_sent = {"option": wanted, "at": now.isoformat(), "own": False}
            return False
        if sent is not None and sent.get("own") is not False and not decision.schedule_guard:
            try:
                since = now - datetime.fromisoformat(str(sent.get("at")))
            except ValueError:
                since = timedelta.max
            if since < timedelta(minutes=settings.schedule_min_switch_minutes):
                self._log_once("schedule_hold", f"Väntar med byte till värmeschema {wanted}",
                               f"Vem: Värmestyrning. Varför: minst "
                               f"{settings.schedule_min_switch_minutes} min mellan byten")
                return False
        self._last_logged.pop("schedule_hold", None)
        await self._call(
            "select", "select_option",
            {"entity_id": config.schedule_entity, "option": wanted},
            f"Värmeschema {schedule_now} → {wanted}", cause,
        )
        self.schedule_sent = {"option": wanted, "at": now.isoformat(), "own": True}
        return True

    @staticmethod
    def _sent_within(sent: Mapping[str, Any], now: datetime, seconds: float) -> bool:
        try:
            return (now - datetime.fromisoformat(str(sent.get("at")))).total_seconds() < seconds
        except ValueError:
            return False

    def _unavailable_long(self, key: str, now: datetime) -> bool:
        since = self._unavailable_since.setdefault(key, now)
        return now - since >= timedelta(minutes=UNAVAILABLE_LOG_MINUTES)

    def _changed_by_other(self, state: Any, sent: Mapping[str, Any]) -> bool:
        try:
            sent_at = datetime.fromisoformat(str(sent.get("at")))
        except ValueError:
            return False
        changed = getattr(state, "last_changed", None)
        if not isinstance(changed, datetime):
            return False
        return (changed - sent_at).total_seconds() > OWN_COMMAND_GRACE_SECONDS

    async def _apply_ac(
        self, config: HeatingConfig, settings: HeatingSettings, decision: HeatingDecision,
        ac_state: Any, now: datetime,
    ) -> bool:
        command = decision.ac
        if ac_state is None or ac_state.state in UNAVAILABLE:
            if self._unavailable_long("ac", now):
                self._log_once("ac_wait", f"Väntar på {config.ac_entity}",
                               "Vem: Värmestyrning. Varför: värmepumpen har varit otillgänglig "
                               f"i över {UNAVAILABLE_LOG_MINUTES} min")
            return False
        self._unavailable_since.pop("ac", None)
        self._last_logged.pop("ac_wait", None)
        if command.mode == "keep":
            return False
        mode_now = ac_state.state
        temp_now = ac_state.attributes.get("temperature")
        reason = decision.ac_reason
        limited = self._load_limited(command, mode_now, now)
        if limited is not None:
            command, reason = AcCommand("off"), f"{limited}; {decision.ac_reason}"
        matches = (
            (command.mode == "off" and mode_now == "off")
            or (command.mode == "heat" and mode_now == "heat"
                and isinstance(temp_now, (int, float)) and not isinstance(temp_now, bool)
                and float(temp_now) == command.temperature)
        )
        cause = f"Vem: {self._who()}. Varför: {reason}"
        if not self.live:
            if not matches:
                self._log_once("shadow_ac",
                               f"Skuggläge: skulle sätta värmepumpen till {command.describe()}",
                               cause)
            else:
                self._last_logged.pop("shadow_ac", None)
            return False
        sent = self.ac_sent
        if sent is not None and self.ac_override_until is None:
            sent_matches = (
                mode_now == sent.get("mode")
                and (mode_now != "heat" or temp_now == sent.get("temperature"))
            )
            if not sent_matches and self._changed_by_other(ac_state, sent):
                self.ac_override_until = now + timedelta(hours=settings.manual_override_hours)
                self.ac_sent = None
                self._log_once(
                    "ac_override",
                    f"Värmepumpen ändrad till {mode_now} {temp_now} av någon annan",
                    "Vem: någon annan. Varför: okänt; värmestyrningen rör inte pumpen förrän "
                    f"{dt_util.as_local(self.ac_override_until):%H:%M}",
                )
                return True
        if self.ac_override_until is not None:
            if now < self.ac_override_until:
                return False
            self.ac_override_until = None
            self._last_logged.pop("ac_override", None)
        if matches:
            if sent is None or sent.get("mode") != command.mode:
                self.ac_sent = {"mode": command.mode, "temperature": command.temperature,
                                "at": now.isoformat()}
            return False
        switching = (command.mode == "off") != (mode_now == "off")
        if switching and limited is None and self.ac_switched_at is not None:
            if now - self.ac_switched_at < timedelta(minutes=settings.ac_min_switch_minutes):
                self._log_once("ac_hold", f"Väntar med att sätta värmepumpen till "
                               f"{command.describe()}",
                               f"Vem: Värmestyrning. Varför: minst "
                               f"{settings.ac_min_switch_minutes} min mellan av och på")
                return False
        self._last_logged.pop("ac_hold", None)
        await self._send_ac(config, command, mode_now, temp_now, cause)
        if switching:
            self.ac_switched_at = now
        self.ac_sent = {"mode": command.mode, "temperature": command.temperature,
                        "at": self.clock().isoformat()}
        return True

    async def _send_ac(
        self, config: HeatingConfig, command: AcCommand, mode_now: str, temp_now: Any, cause: str
    ) -> None:
        before = "av" if mode_now == "off" else f"{mode_now} {temp_now}"
        if command.mode == "off":
            await self._call("climate", "turn_off", {"entity_id": config.ac_entity},
                             f"Värmepump {before} → av", cause)
            return
        context = await self._call(
            "climate", "set_temperature",
            {"entity_id": config.ac_entity, "temperature": command.temperature,
             "hvac_mode": "heat"},
            f"Värmepump {before} → värme {command.temperature:g} °C", cause,
        )
        state = self._state(config.ac_entity)
        fan_modes = [] if state is None else list(state.attributes.get("fan_modes") or [])
        fan = config.fan_mode
        if fan and (not fan_modes or fan in fan_modes) and (
            state is None or state.attributes.get("fan_mode") != fan
        ):
            await self.runtime.hass.services.async_call(
                "climate", "set_fan_mode", {"entity_id": config.ac_entity, "fan_mode": fan},
                blocking=True, context=context,
            )

    # ----- presentation ----------------------------------------------------------------

    def break_even(self) -> float | None:
        config = self.config
        if self.outdoor_c is None:
            return None
        try:
            curve = config.curve
        except ValueError:
            return None
        return round(break_even_spot(curve, self.outdoor_c, self.settings,
                                     includes_vat=config.price_includes_vat), 3)

    def attributes(self) -> dict[str, Any]:
        decision = self.decision
        current = None if decision is None else decision.current
        settings = self.settings
        return {
            "reason": self.reason,
            "live_control": self.live,
            "cheapest_source": None if decision is None else (
                "heat_pump" if decision.pump_cheaper else "district_heating"
            ),
            "outdoor_temperature": self.outdoor_c,
            "indoor_temperature": self.indoor_c,
            "cop": None if current is None else round(current.cop, 2),
            "electricity_price": None if current is None else round(current.spot, 3),
            "heat_pump_cost_per_kwh_heat": None if current is None else round(current.pump_cost, 3),
            "district_heating_cost_per_kwh_heat": round(settings.district_cost, 3),
            "break_even_price": self.break_even(),
            "wanted_heat_pump": None if decision is None else decision.ac.describe(),
            "heat_pump_reason": None if decision is None else decision.ac_reason,
            "wanted_schedule": None if decision is None else decision.schedule,
            "schedule_reason": None if decision is None else decision.schedule_reason,
            "preheating": None if decision is None else decision.preheat,
            "heating_season": self.season_heating,
            "summer_mode": self.summer,
            "phase_headroom_a": None if self.headroom_a is None else round(self.headroom_a, 1),
            "load_hold_until": (
                None if self.load_hold_until is None else self.load_hold_until.isoformat()
            ),
            "heat_pump_override_until": (
                None if self.ac_override_until is None else self.ac_override_until.isoformat()
            ),
            "schedule_override_until": (
                None if self.schedule_override_until is None
                else self.schedule_override_until.isoformat()
            ),
            "plan": source_blocks(self.slots),
            "slots": [slot.as_dict() for slot in self.slots[:96]],
            "recent_actions": list(self.recent),
        }
