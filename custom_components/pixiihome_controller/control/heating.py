"""Pure heating decisions: air-to-air heat pump or district heating, by price.

No Home Assistant calls. ``heating_controller`` reads the climate entity, the
district-heating schedule select, temperatures, the weather forecast and the
electricity price, asks these functions what to do and performs the calls.

Cost of one kWh of heat:

* heat pump: electricity price per kWh / effective COP at the outdoor temperature;
* district heating: its energy price per kWh including VAT.

The electricity price is the spot price (with or without VAT, as the price
sensor gives it) plus grid fee, energy tax and supplier markup, all with VAT.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from math import isfinite
from typing import Any

CONF_HEATING = "heating"

# Mitsubishi MSZ-FH35VE / MUZ-FH35VEHZ: certified EN 14825 values (Eurovent) at
# +7 (rated 4.0 kW / 0.80 kW), +2, -7 and -10 °C (full 4.0 kW). Values below
# -10 °C are not published; -15/-20/-25 are conservative estimates. +12 is
# kept below the certified part-load value because the unit rarely runs that
# lightly when it is used for heating.
DEFAULT_COP_CURVE = "-25:1.6, -20:1.8, -15:2.0, -10:2.1, -7:3.0, 2:4.6, 7:5.0, 12:5.5"

# How far ahead the district-heating schedule decision looks, and what share
# of that time must favour district heating before radiators take over.
SCHEDULE_LOOKAHEAD = timedelta(hours=3)
SCHEDULE_DISTRICT_SHARE = 0.5
PLAN_HORIZON = timedelta(hours=36)
SUMMER_MONTHS = range(4, 10)  # 1 April – 30 September


def _finite(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)


def parse_cop_curve(text: str) -> tuple[tuple[float, float], ...]:
    """Parse ``"-7:3.0, 2:4.6"`` into sorted (outdoor °C, COP) points."""
    if not isinstance(text, str):
        raise ValueError("invalid_cop_curve")
    points: dict[float, float] = {}
    for part in text.replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        temp_text, sep, cop_text = part.partition(":")
        if not sep:
            raise ValueError("invalid_cop_curve")
        try:
            temp = float(temp_text.strip().replace("−", "-"))
            cop = float(cop_text.strip().replace(",", "."))
        except ValueError as error:
            raise ValueError("invalid_cop_curve") from error
        if not (isfinite(temp) and isfinite(cop)) or not -40 <= temp <= 30 or not 0.5 <= cop <= 10:
            raise ValueError("invalid_cop_curve")
        points[temp] = cop
    if len(points) < 2:
        raise ValueError("invalid_cop_curve")
    return tuple(sorted(points.items()))


def cop_at(curve: Sequence[tuple[float, float]], outdoor_c: float) -> float:
    """Linear interpolation; flat beyond the first and last point."""
    if outdoor_c <= curve[0][0]:
        return curve[0][1]
    if outdoor_c >= curve[-1][0]:
        return curve[-1][1]
    for (t1, c1), (t2, c2) in zip(curve, curve[1:], strict=False):
        if t1 <= outdoor_c <= t2:
            return c1 + (c2 - c1) * (outdoor_c - t1) / (t2 - t1)
    return curve[-1][1]


@dataclass(frozen=True)
class HeatingConfig:
    """Entity bindings for the heat pump, the radiator schedule and temperatures."""

    ac_entity: str = ""
    schedule_entity: str = ""
    indoor_temperature_entity: str = ""
    outdoor_temperature_entity: str = ""
    weather_entity: str = ""
    price_entity: str = ""
    schedule_cold: str = "Standard"
    schedule_mild: str = "Svalt"
    schedule_summer: str = "No Heating"
    fan_mode: str = "auto"
    price_includes_vat: bool = True
    cop_curve: str = DEFAULT_COP_CURVE

    def __post_init__(self) -> None:
        domains = {
            "ac_entity": ("climate.",),
            "schedule_entity": ("select.",),
            "indoor_temperature_entity": ("sensor.",),
            "outdoor_temperature_entity": ("sensor.", "weather."),
            "weather_entity": ("weather.",),
            "price_entity": ("sensor.",),
        }
        for key, prefixes in domains.items():
            value = getattr(self, key)
            if not isinstance(value, str) or (value and not value.startswith(prefixes)):
                raise ValueError("invalid_entity")
        for key in ("schedule_cold", "schedule_mild", "schedule_summer", "fan_mode"):
            if not isinstance(getattr(self, key), str):
                raise ValueError("invalid_config")
        if type(self.price_includes_vat) is not bool:
            raise ValueError("invalid_config")
        parse_cop_curve(self.cop_curve)

    @property
    def configured(self) -> bool:
        return bool(self.ac_entity)

    @property
    def curve(self) -> tuple[tuple[float, float], ...]:
        return parse_cop_curve(self.cop_curve)

    def as_dict(self) -> dict[str, Any]:
        return dict(vars(self))

    @classmethod
    def from_mapping(cls, value: object) -> HeatingConfig:
        if not isinstance(value, Mapping):
            return cls()
        data: dict[str, Any] = {}
        for key, item in value.items():
            if key not in cls.__dataclass_fields__:
                continue
            if item is None:
                item = "" if isinstance(getattr(cls, key, ""), str) else item
            data[key] = item
        return cls(**data)


@dataclass(frozen=True)
class HeatingSettings:
    """The ``heating_*`` operational settings as plain numbers."""

    district_price_sek_per_mwh: float = 831.2
    grid_fee_sek_per_kwh: float = 0.20
    energy_tax_sek_per_kwh: float = 0.36
    supplier_markup_sek_per_kwh: float = 0.0
    vat_percent: float = 25.0
    cop_factor_percent: float = 85.0
    min_advantage_sek_per_kwh: float = 0.05
    ac_day_mild_c: float = 22.0
    ac_night_mild_c: float = 18.0
    ac_morning_cold_c: float = 25.0
    ac_day_cold_c: float = 24.0
    ac_night_cold_c: float = 19.0
    morning_hour: int = 6
    day_hour: int = 7
    night_hour: int = 21
    cold_outdoor_c: float = 0.0
    pump_min_outdoor_c: float = -15.0
    min_indoor_c: float = 19.5
    summer_indoor_c: float = 25.0
    summer_resume_indoor_c: float = 20.0
    season_off_outdoor_c: float = 12.0
    season_on_outdoor_c: float = 10.0
    preheat_enabled: bool = False
    preheat_c: float = 1.0
    preheat_hours: float = 2.0
    preheat_max_indoor_c: float = 23.0
    ac_min_switch_minutes: int = 30
    schedule_min_switch_minutes: int = 120
    manual_override_hours: float = 3.0

    @classmethod
    def from_getter(cls, get: Callable[[str], Any]) -> HeatingSettings:
        values: dict[str, Any] = {}
        for name in cls.__dataclass_fields__:
            try:
                value = get(f"heating_{name}")
            except (KeyError, AttributeError):
                continue
            if value is not None:
                values[name] = value
        return cls(**values)

    @property
    def vat(self) -> float:
        return 1 + self.vat_percent / 100

    @property
    def district_cost(self) -> float:
        """District heating per kWh of heat, VAT included."""
        return self.district_price_sek_per_mwh / 1000 * self.vat

    def electricity_adder(self) -> float:
        """Grid fee, tax and markup per kWh, VAT included."""
        return (
            self.grid_fee_sek_per_kwh + self.energy_tax_sek_per_kwh
            + self.supplier_markup_sek_per_kwh
        ) * self.vat


def electricity_cost(spot: float, settings: HeatingSettings, *, includes_vat: bool) -> float:
    """Total price of one kWh of electricity bought from the grid."""
    return spot * (1.0 if includes_vat else settings.vat) + settings.electricity_adder()


def effective_cop(curve: Sequence[tuple[float, float]], outdoor_c: float,
                  settings: HeatingSettings) -> float:
    return max(0.1, cop_at(curve, outdoor_c) * settings.cop_factor_percent / 100)


def break_even_spot(curve: Sequence[tuple[float, float]], outdoor_c: float,
                    settings: HeatingSettings, *, includes_vat: bool) -> float:
    """Spot price (as the price sensor shows it) where both heat sources cost the same."""
    total = settings.district_cost * effective_cop(curve, outdoor_c, settings)
    spot = total - settings.electricity_adder()
    return spot if includes_vat else spot / settings.vat


@dataclass(frozen=True)
class SlotCost:
    start: datetime
    end: datetime
    spot: float
    outdoor_c: float
    cop: float
    pump_cost: float
    district_cost: float
    # The electricity is valued at a battery discharge's charge price, not spot.
    battery: bool = False

    @property
    def pump_cheaper(self) -> bool:
        return self.pump_cost < self.district_cost

    @property
    def advantage(self) -> float:
        """Positive when the heat pump is cheaper (SEK per kWh of heat)."""
        return self.district_cost - self.pump_cost

    def as_dict(self) -> dict[str, Any]:
        return {
            "start": self.start.isoformat(),
            "source": "heat_pump" if self.pump_cheaper else "district_heating",
            "spot": round(self.spot, 3),
            "outdoor_c": round(self.outdoor_c, 1),
            "cop": round(self.cop, 2),
            "pump_cost": round(self.pump_cost, 3),
            "district_cost": round(self.district_cost, 3),
            "battery": self.battery,
        }


def slot_costs(
    prices: Sequence[Any],
    outdoor_at: Callable[[datetime], float],
    curve: Sequence[tuple[float, float]],
    settings: HeatingSettings,
    *,
    includes_vat: bool,
    now: datetime,
    horizon: timedelta = PLAN_HORIZON,
) -> list[SlotCost]:
    """Cost of heat from each source for every price interval from now on."""
    result: list[SlotCost] = []
    for interval in prices:
        start, end = interval.start, interval.end
        price = getattr(interval, "price_sek_per_kwh", None)
        if end <= now or start >= now + horizon or not _finite(price):
            continue
        assert isinstance(price, (int, float))
        outdoor = outdoor_at(start + (end - start) / 2)
        cop = effective_cop(curve, outdoor, settings)
        el = electricity_cost(float(price), settings, includes_vat=includes_vat)
        result.append(SlotCost(start, end, float(price), outdoor, cop, el / cop,
                               settings.district_cost,
                               getattr(interval, "battery", False) is True))
    return result


@dataclass(frozen=True)
class AcCommand:
    """What the heat pump should do: ``heat`` at a temperature, or ``off``."""

    mode: str  # "heat" | "off" | "keep"
    temperature: float | None = None

    def describe(self) -> str:
        if self.mode == "heat" and self.temperature is not None:
            return f"värme {self.temperature:g} °C"
        return "av" if self.mode == "off" else "oförändrad"


@dataclass(frozen=True)
class HeatingInputs:
    now_local: datetime
    indoor_c: float | None
    outdoor_c: float
    slots: Sequence[SlotCost]
    schedule_now: str | None
    ac_mode_now: str | None
    pump_on_before: bool
    season_heating_before: bool
    summer_before: bool


@dataclass(frozen=True)
class HeatingDecision:
    schedule: str | None
    schedule_reason: str
    schedule_guard: bool
    ac: AcCommand
    ac_reason: str
    pump_cheaper: bool
    season_heating: bool
    summer: bool
    current: SlotCost | None
    preheat: bool = False
    details: dict[str, Any] = field(default_factory=dict)


def _money(value: float) -> str:
    return f"{value:.2f}".replace(".", ",")


def _temp(value: float) -> str:
    return f"{value:.1f}".replace(".", ",").replace(",0", "")


def decide(
    config: HeatingConfig, settings: HeatingSettings, inputs: HeatingInputs
) -> HeatingDecision:
    """One decision for now: Netatmo schedule and heat pump command, with reasons."""
    now = inputs.now_local
    current = next(
        (s for s in inputs.slots if s.start <= now < s.end),
        inputs.slots[0] if inputs.slots else None,
    )

    # Heat pump cheaper now, with hysteresis around the current state.
    margin = settings.min_advantage_sek_per_kwh
    if current is None:
        pump_cheaper = inputs.pump_on_before
    elif inputs.pump_on_before:
        pump_cheaper = current.pump_cost <= current.district_cost + margin
    else:
        pump_cheaper = current.pump_cost + margin < current.district_cost
    cost_text = (
        "inget elpris"
        if current is None
        else (
            f"pumpen {_money(current.pump_cost)} kr/kWh värme (el {_money(current.spot)} kr"
            f"{' från batteriet' if current.battery else ''}, "
            f"COP {current.cop:.1f} vid {_temp(current.outdoor_c)} °C) mot fjärrvärme "
            f"{_money(current.district_cost)} kr"
        )
    )

    # Heating season for the heat pump (hysteresis between the two limits).
    if inputs.season_heating_before:
        season = inputs.outdoor_c <= settings.season_off_outdoor_c
    else:
        season = inputs.outdoor_c < settings.season_on_outdoor_c

    # Summer: no radiator heating when it is warm indoors (1 April – 30 September).
    indoor = inputs.indoor_c
    summer = False
    if now.month in SUMMER_MONTHS and indoor is not None:
        if inputs.summer_before or inputs.schedule_now == config.schedule_summer:
            summer = indoor >= settings.summer_resume_indoor_c
        else:
            summer = indoor > settings.summer_indoor_c

    # District heating schedule.
    guard = False
    upcoming = [s for s in inputs.slots if s.end > now and s.start < now + SCHEDULE_LOOKAHEAD]
    district_share = (
        sum(1 for s in upcoming if not s.pump_cheaper) / len(upcoming) if upcoming else 0.0
    )
    if summer:
        schedule = config.schedule_summer
        schedule_reason = (
            f"inne {_temp(indoor or 0)} °C över {_temp(settings.summer_indoor_c)} °C "
            "under sommarhalvåret"
        )
    elif indoor is not None and indoor < settings.min_indoor_c:
        schedule, guard = config.schedule_cold, True
        schedule_reason = (
            f"inne {_temp(indoor)} °C under lägsta {_temp(settings.min_indoor_c)} °C"
        )
    elif inputs.outdoor_c < settings.pump_min_outdoor_c:
        schedule = config.schedule_cold
        schedule_reason = (
            f"ute {_temp(inputs.outdoor_c)} °C, under pumpens gräns "
            f"{_temp(settings.pump_min_outdoor_c)} °C"
        )
    elif inputs.outdoor_c < settings.cold_outdoor_c:
        schedule = config.schedule_cold
        schedule_reason = (
            f"ute {_temp(inputs.outdoor_c)} °C, under {_temp(settings.cold_outdoor_c)} °C"
        )
    elif district_share >= SCHEDULE_DISTRICT_SHARE:
        schedule = config.schedule_cold
        schedule_reason = (
            f"fjärrvärmen är billigast {round(district_share * 100)} % av de närmaste "
            f"{int(SCHEDULE_LOOKAHEAD.total_seconds() // 3600)} timmarna"
        )
    else:
        schedule = config.schedule_mild
        schedule_reason = (
            f"ute {_temp(inputs.outdoor_c)} °C och pumpen billigast "
            f"{round((1 - district_share) * 100)} % av de närmaste timmarna"
        )

    # Heat pump.
    preheat = False
    if inputs.ac_mode_now not in (None, "off", "heat"):
        ac, ac_reason = AcCommand("keep"), f"pumpen står i läge {inputs.ac_mode_now}, rör den inte"
    elif not season:
        ac = AcCommand("off")
        ac_reason = (
            f"ute {_temp(inputs.outdoor_c)} °C, över {_temp(settings.season_off_outdoor_c)} °C"
        )
    elif schedule == config.schedule_summer:
        ac, ac_reason = AcCommand("off"), "sommarläge, ingen värme behövs"
    elif not pump_cheaper:
        ac, ac_reason = AcCommand("off"), f"fjärrvärmen billigast: {cost_text}"
    else:
        # The higher (Standard) setpoints follow cold weather or a cold house, not a
        # schedule change made only because district heating is cheaper soon.
        cold = schedule == config.schedule_cold and (
            guard or inputs.outdoor_c < settings.cold_outdoor_c
        )
        hour = now.hour + now.minute / 60
        first = settings.morning_hour if cold else settings.day_hour
        if hour >= settings.night_hour or hour < first:
            target = settings.ac_night_cold_c if cold else settings.ac_night_mild_c
            period = "natt"
        elif cold and hour < settings.day_hour:
            target, period = settings.ac_morning_cold_c, "morgon"
        else:
            target, period = (settings.ac_day_cold_c if cold else settings.ac_day_mild_c), "dag"
        ac_reason = (
            f"pumpen billigast: {cost_text}; {period}, "
            f"{'kall' if cold else 'mild'} nivå, schema {schedule}"
        )
        if settings.preheat_enabled and settings.preheat_c > 0 and (
            indoor is None or indoor < settings.preheat_max_indoor_c
        ):
            soon = [
                s for s in inputs.slots
                if now <= s.start < now + timedelta(hours=settings.preheat_hours)
            ]
            expensive = next((s for s in soon if not s.pump_cheaper), None)
            if expensive is not None:
                preheat = True
                target += settings.preheat_c
                ac_reason += (
                    f"; förvärmer +{_temp(settings.preheat_c)} °C före "
                    f"{expensive.start.astimezone(now.tzinfo).strftime('%H:%M')} "
                    "då fjärrvärmen blir billigast"
                )
        ac = AcCommand("heat", float(min(31.0, max(16.0, round(target)))))

    return HeatingDecision(
        schedule=schedule,
        schedule_reason=schedule_reason,
        schedule_guard=guard,
        ac=ac,
        ac_reason=ac_reason,
        pump_cheaper=pump_cheaper,
        season_heating=season,
        summer=summer,
        current=current,
        preheat=preheat,
        details={"district_share_next_hours": round(district_share, 2)},
    )


def source_blocks(slots: Sequence[SlotCost]) -> list[dict[str, Any]]:
    """Merge adjacent slots with the same cheapest source, for display."""
    blocks: list[dict[str, Any]] = []
    for slot in slots:
        source = "heat_pump" if slot.pump_cheaper else "district_heating"
        if blocks and blocks[-1]["source"] == source and blocks[-1]["_end"] == slot.start:
            blocks[-1]["_end"] = slot.end
            blocks[-1]["end"] = slot.end.isoformat()
            continue
        blocks.append({
            "start": slot.start.isoformat(), "end": slot.end.isoformat(), "_end": slot.end,
            "source": source,
        })
    for block in blocks:
        block.pop("_end", None)
    return blocks


__all__ = [
    "CONF_HEATING",
    "DEFAULT_COP_CURVE",
    "AcCommand",
    "HeatingConfig",
    "HeatingDecision",
    "HeatingInputs",
    "HeatingSettings",
    "SlotCost",
    "break_even_spot",
    "cop_at",
    "decide",
    "effective_cop",
    "electricity_cost",
    "parse_cop_curve",
    "slot_costs",
    "source_blocks",
]
