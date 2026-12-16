"""Price-controlled heating: heat pump versus district heating."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from custom_components.pixiihome_controller.control.heating import (
    DEFAULT_COP_CURVE,
    HeatingConfig,
    HeatingInputs,
    HeatingSettings,
    break_even_spot,
    cop_at,
    decide,
    electricity_cost,
    parse_cop_curve,
    slot_costs,
    source_blocks,
)
from custom_components.pixiihome_controller.control.load_balancing import PhaseSample
from custom_components.pixiihome_controller.control.settings import (
    SETTING_SPECS,
    OperationalSettings,
)
from custom_components.pixiihome_controller.devices import PixiiFeature, setting_feature
from custom_components.pixiihome_controller.heating_controller import HeatingController

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
CURVE = parse_cop_curve(DEFAULT_COP_CURVE)
CONFIG = HeatingConfig(ac_entity="climate.ac", schedule_entity="select.tallen")


@dataclass(frozen=True)
class Price:
    start: datetime
    end: datetime
    price_sek_per_kwh: float


def quarters(start: datetime, prices: list[float]) -> list[Price]:
    return [
        Price(start + timedelta(minutes=15 * i), start + timedelta(minutes=15 * (i + 1)), p)
        for i, p in enumerate(prices)
    ]


def slots(prices: list[float], outdoor: float, start: datetime = NOW, **settings: Any):
    return slot_costs(
        quarters(start, prices), lambda _when: outdoor, CURVE, HeatingSettings(**settings),
        includes_vat=True, now=start,
    )


def inputs(now: datetime = NOW, *, outdoor: float = 3.0, prices: list[float] | None = None,
           **overrides: Any) -> HeatingInputs:
    values: dict[str, Any] = {
        "now_local": now,
        "indoor_c": 21.0,
        "outdoor_c": outdoor,
        "slots": slots(prices or [1.0] * 16, outdoor, start=now),
        "schedule_now": "Svalt",
        "ac_mode_now": "off",
        "pump_on_before": False,
        "season_heating_before": True,
        "summer_before": False,
    }
    values.update(overrides)
    return HeatingInputs(**values)


# ----- economics -------------------------------------------------------------------------


def test_cop_curve_matches_manufacturer_points_and_interpolates() -> None:
    assert cop_at(CURVE, -7) == pytest.approx(3.0)
    assert cop_at(CURVE, 2) == pytest.approx(4.6)
    assert cop_at(CURVE, 7) == pytest.approx(5.0)
    assert cop_at(CURVE, -2.5) == pytest.approx(3.8)
    assert cop_at(CURVE, -40) == pytest.approx(1.6)
    assert cop_at(CURVE, 30) == pytest.approx(5.5)
    with pytest.raises(ValueError):
        parse_cop_curve("garbage")
    with pytest.raises(ValueError):
        parse_cop_curve("5:3")
    assert parse_cop_curve("2:4.6; −7:3") == ((-7.0, 3.0), (2.0, 4.6))


def test_prices_follow_fredriks_tariff() -> None:
    settings = HeatingSettings()
    assert settings.district_cost == pytest.approx(1.039)
    assert settings.electricity_adder() == pytest.approx(0.70)
    assert electricity_cost(2.0, settings, includes_vat=True) == pytest.approx(2.70)
    assert electricity_cost(2.0, settings, includes_vat=False) == pytest.approx(3.20)
    # Break-even at -7 °C: 1.039 * 3.0 * 0.85 - 0.70.
    even = break_even_spot(CURVE, -7, settings, includes_vat=True)
    assert even == pytest.approx(1.9495, abs=1e-3)
    raw = HeatingSettings(cop_factor_percent=100)
    assert break_even_spot(CURVE, -7, raw, includes_vat=True) == pytest.approx(2.417, abs=1e-3)


def test_slots_cost_heat_from_each_source() -> None:
    result = slots([1.0, 4.0], 2.0)
    assert result[0].pump_cheaper and not result[1].pump_cheaper
    assert result[0].pump_cost == pytest.approx(1.70 / (4.6 * 0.85))
    assert [b["source"] for b in source_blocks(result)] == ["heat_pump", "district_heating"]


# ----- decisions ---------------------------------------------------------------------------


def test_mild_and_cheap_gives_svalt_and_default_temperatures() -> None:
    day = decide(CONFIG, HeatingSettings(), inputs())
    assert day.schedule == "Svalt" and day.ac.mode == "heat" and day.ac.temperature == 22
    assert "pumpen billigast" in day.ac_reason
    night = decide(CONFIG, HeatingSettings(), inputs(NOW.replace(hour=22)))
    assert night.ac.temperature == 18
    early = decide(CONFIG, HeatingSettings(), inputs(NOW.replace(hour=6, minute=30)))
    assert early.ac.temperature == 18  # mild schedule has no morning boost


def test_cold_and_cheap_pump_keeps_svalt_and_raises_the_pump() -> None:
    settings = HeatingSettings()
    cold = dict(outdoor=-3.0, prices=[0.5] * 16)
    day = decide(CONFIG, settings, inputs(**cold))
    assert day.schedule == "Svalt" and day.ac.temperature == 24
    assert "kall nivå (ute under 0 °C)" in day.ac_reason
    morning = decide(CONFIG, settings, inputs(NOW.replace(hour=6, minute=15), **cold))
    assert morning.ac.temperature == 25
    night = decide(CONFIG, settings, inputs(NOW.replace(hour=23), **cold))
    assert night.ac.temperature == 19


def test_below_zero_the_radiators_follow_the_price_only() -> None:
    settings = HeatingSettings()
    # Night 14-15 Dec: about 0 to -2 °C and cheap electricity. The pump is the
    # cheaper heat, so the radiators stay on Svalt instead of being forced to Standard.
    night = decide(CONFIG, settings, inputs(NOW.replace(hour=23), outdoor=-2.0,
                                            prices=[1.0] * 16))
    assert night.pump_cheaper and night.schedule == "Svalt"
    assert night.ac.mode == "heat" and night.ac.temperature == 19
    # The same cold night with expensive electricity: district heating takes over.
    dear = decide(CONFIG, settings, inputs(NOW.replace(hour=23), outdoor=-2.0,
                                           prices=[5.0] * 16))
    assert dear.schedule == "Standard" and dear.ac.mode == "off"
    assert "fjärrvärmen är billigast" in dear.schedule_reason


def test_expensive_electricity_turns_the_pump_off_and_radiators_take_over() -> None:
    decision = decide(CONFIG, HeatingSettings(), inputs(prices=[5.0] * 16))
    assert decision.ac.mode == "off" and "fjärrvärmen billigast" in decision.ac_reason
    assert decision.schedule == "Standard"
    assert "fjärrvärmen är billigast" in decision.schedule_reason


def test_short_expensive_spell_keeps_svalt() -> None:
    decision = decide(CONFIG, HeatingSettings(), inputs(prices=[5.0] * 2 + [1.0] * 14))
    assert decision.ac.mode == "off" and decision.schedule == "Svalt"


def test_hysteresis_keeps_the_current_source_near_break_even() -> None:
    settings = HeatingSettings()
    # At +3 °C break-even is ~3.43 kr; 3.45 is just above it.
    on = decide(CONFIG, settings, inputs(prices=[3.45] * 16, pump_on_before=True))
    off = decide(CONFIG, settings, inputs(prices=[3.45] * 16, pump_on_before=False))
    assert on.pump_cheaper and not off.pump_cheaper


def test_comfort_guard_capacity_limit_and_summer() -> None:
    settings = HeatingSettings()
    guard = decide(CONFIG, settings, inputs(indoor_c=19.0))
    assert guard.schedule == "Standard" and guard.schedule_guard
    frost = decide(CONFIG, settings, inputs(outdoor=-18.0, prices=[0.1] * 16))
    assert frost.schedule == "Standard" and "kapacitet" not in frost.schedule_reason
    july = NOW.replace(month=7)
    summer = decide(CONFIG, settings, inputs(july, indoor_c=26.0, outdoor=11.0))
    assert summer.schedule == "No Heating" and summer.ac.mode == "off"
    stays = decide(CONFIG, settings, inputs(july, indoor_c=22.0, summer_before=True))
    assert stays.summer
    back = decide(CONFIG, settings, inputs(july, indoor_c=19.4, summer_before=True))
    assert not back.summer and back.schedule == "Standard"  # also the 19.5 °C guard
    winter = decide(CONFIG, settings, inputs(indoor_c=26.0))
    assert not winter.summer


def test_heating_season_has_hysteresis_and_cooling_is_left_alone() -> None:
    settings = HeatingSettings()
    warm = decide(CONFIG, settings, inputs(outdoor=13.0))
    assert not warm.season_heating and warm.ac.mode == "off"
    still_warm = decide(CONFIG, settings, inputs(outdoor=11.0, season_heating_before=False))
    assert not still_warm.season_heating
    cooling = decide(CONFIG, settings, inputs(ac_mode_now="cool"))
    assert cooling.ac.mode == "keep"


def test_preheat_raises_the_setpoint_before_an_expensive_spell() -> None:
    prices = [1.0] * 4 + [5.0] * 12
    plain = decide(CONFIG, HeatingSettings(), inputs(prices=prices))
    assert plain.ac.temperature == 22 and not plain.preheat
    pre = decide(CONFIG, HeatingSettings(preheat_enabled=True), inputs(prices=prices))
    assert pre.preheat and pre.ac.temperature == 23 and "förvärmer" in pre.ac_reason
    warm = decide(CONFIG, HeatingSettings(preheat_enabled=True),
                  inputs(prices=prices, indoor_c=23.5))
    assert not warm.preheat


def test_settings_default_off_and_group_under_heating() -> None:
    defaults = OperationalSettings.defaults()
    for key in ("heating_control_enabled", "heating_live_control", "heating_preheat_enabled",
                "heating_battery_aware", "heating_load_balancing_enabled"):
        assert defaults.get(key) is False
    heating_keys = [key for key in SETTING_SPECS if key.startswith("heating_")]
    assert all(setting_feature(key) is PixiiFeature.HEATING for key in heating_keys)
    settings = HeatingSettings.from_getter(defaults.get)
    assert settings == HeatingSettings()


def test_config_validates_entities_and_curve() -> None:
    with pytest.raises(ValueError):
        HeatingConfig(ac_entity="switch.ac")
    with pytest.raises(ValueError):
        HeatingConfig(cop_curve="1:2")
    config = HeatingConfig.from_mapping({"ac_entity": "climate.ac", "price_entity": None})
    assert config.configured and config.price_entity == ""
    assert HeatingConfig.from_mapping(config.as_dict()) == config


# ----- controller --------------------------------------------------------------------------


class FakeStates:
    def __init__(self) -> None:
        self.values: dict[str, SimpleNamespace] = {}

    def set(self, entity_id: str, state: object, changed: datetime = NOW, **attributes: object):
        self.values[entity_id] = SimpleNamespace(
            entity_id=entity_id, state=str(state), attributes=attributes,
            last_changed=changed, last_updated=changed,
        )

    def get(self, entity_id: str) -> SimpleNamespace | None:
        return self.values.get(entity_id)


class FakeServices:
    def __init__(self, states: FakeStates, forecast: list[dict[str, Any]]) -> None:
        self.calls: list[tuple[str, str, dict[str, Any]]] = []
        self.states = states
        self.forecast = forecast

    async def async_call(self, domain, service, data, blocking=False, context=None,
                         return_response=False):
        if service == "get_forecasts":
            return {data["entity_id"]: {"forecast": self.forecast}}
        assert context is not None
        self.calls.append((domain, service, dict(data)))
        return None


class FakeBus:
    def __init__(self) -> None:
        self.messages: list[str] = []

    def async_fire(self, event, data, context=None):
        if event == "logbook_entry":
            self.messages.append(data["message"])


def make_controller(settings: dict[str, Any], prices: list[float], *, outdoor: float = 3.0,
                    options: dict[str, Any] | None = None):
    states = FakeStates()
    forecast = [
        {"datetime": (NOW + timedelta(hours=h)).isoformat(), "temperature": outdoor}
        for h in range(0, 12)
    ]
    services, bus = FakeServices(states, forecast), FakeBus()
    hass = SimpleNamespace(states=states, services=services, bus=bus)
    operational = OperationalSettings.defaults()
    for key, value in settings.items():
        operational = operational.set(key, value)
    config = {
        "ac_entity": "climate.ac",
        "schedule_entity": "select.tallen",
        "indoor_temperature_entity": "sensor.inne",
        "weather_entity": "weather.home",
        **(options or {}),
    }
    runtime = SimpleNamespace(
        hass=hass, serial="test",
        entry=SimpleNamespace(options={"heating": config}, entry_id="e"),
        operational_settings=operational,
        energy_forecast=SimpleNamespace(price_intervals=lambda: tuple(quarters(NOW, prices))),
        price_optimization_controller=None,
        load_balancing_observer=None,
    )
    clock = [NOW]
    controller = HeatingController(
        runtime,  # type: ignore[arg-type]
        clock_fn=lambda: clock[0],
        monotonic=lambda: (clock[0] - NOW).total_seconds(),
    )
    states.set("climate.ac", "off", temperature=18, fan_modes=["auto", "quiet"], fan_mode="auto")
    states.set("select.tallen", "Svalt", options=["Standard", "Svalt", "No Heating", "Work"])
    states.set("sensor.inne", 21.0)
    states.set("weather.home", "cloudy", temperature=outdoor)
    return controller, hass, clock


@pytest.mark.asyncio
async def test_nothing_happens_when_off() -> None:
    controller, hass, _ = make_controller({}, [1.0] * 16)
    await controller.tick()
    assert controller.status == "disabled" and hass.services.calls == []


@pytest.mark.asyncio
async def test_shadow_mode_only_logs_what_it_would_do() -> None:
    controller, hass, _ = make_controller({"heating_control_enabled": True}, [1.0] * 16)
    await controller.tick()
    assert controller.status == "shadow"
    assert hass.services.calls == []
    assert "Skuggläge: skulle sätta värmepumpen till värme 22 °C" in hass.bus.messages
    await controller.tick()
    assert hass.bus.messages.count(
        "Skuggläge: skulle sätta värmepumpen till värme 22 °C"
    ) == 1
    attrs = controller.attributes()
    assert attrs["cheapest_source"] == "heat_pump" and attrs["break_even_price"] > 3
    assert attrs["plan"][0]["source"] == "heat_pump"


@pytest.mark.asyncio
async def test_live_control_sets_pump_and_schedule_with_reasons() -> None:
    controller, hass, clock = make_controller(
        {"heating_control_enabled": True, "heating_live_control": True}, [1.0] * 16,
    )
    await controller.tick()
    assert controller.status == "active"
    assert ("climate", "set_temperature",
            {"entity_id": "climate.ac", "temperature": 22.0, "hvac_mode": "heat"}
            ) in hass.services.calls
    assert any(m.startswith("Värmepump av → värme 22") for m in hass.bus.messages)
    # Price jumps: the pump goes off and, as the coming hours favour district heating,
    # the schedule waits for its minimum time before going to Standard.
    hass.states.set("climate.ac", "heat", changed=clock[0], temperature=22, fan_mode="auto")
    controller.runtime.energy_forecast = SimpleNamespace(
        price_intervals=lambda: tuple(quarters(NOW, [9.0] * 40)))
    clock[0] = NOW + timedelta(minutes=31)
    hass.services.calls.clear()
    await controller.tick()
    calls = hass.services.calls
    assert ("climate", "turn_off", {"entity_id": "climate.ac"}) in calls
    assert ("select", "select_option",
            {"entity_id": "select.tallen", "option": "Standard"}) in calls


@pytest.mark.asyncio
async def test_pump_waits_minimum_time_between_on_and_off() -> None:
    controller, hass, clock = make_controller(
        {"heating_control_enabled": True, "heating_live_control": True}, [1.0] * 16,
    )
    await controller.tick()
    hass.states.set("climate.ac", "heat", changed=clock[0], temperature=22)
    controller.runtime.energy_forecast = SimpleNamespace(
        price_intervals=lambda: tuple(quarters(NOW, [9.0] * 40)))
    clock[0] = NOW + timedelta(minutes=5)
    hass.services.calls.clear()
    await controller.tick()
    assert not any(c[1] == "turn_off" for c in hass.services.calls)
    assert any(m.startswith("Väntar med att sätta värmepumpen") for m in hass.bus.messages)


@pytest.mark.asyncio
async def test_manual_change_pauses_control() -> None:
    controller, hass, clock = make_controller(
        {"heating_control_enabled": True, "heating_live_control": True}, [1.0] * 16,
    )
    await controller.tick()
    clock[0] = NOW + timedelta(minutes=10)
    hass.states.set("climate.ac", "heat", changed=clock[0], temperature=25)
    hass.services.calls.clear()
    await controller.tick()
    assert hass.services.calls == []
    assert controller.status == "override" and controller.ac_override_until is not None
    clock[0] = NOW + timedelta(hours=3, minutes=11)
    await controller.tick()
    assert ("climate", "set_temperature",
            {"entity_id": "climate.ac", "temperature": 22.0, "hvac_mode": "heat"}
            ) in hass.services.calls


@pytest.mark.asyncio
async def test_unavailable_schedule_is_waited_for() -> None:
    controller, hass, clock = make_controller(
        {"heating_control_enabled": True, "heating_live_control": True}, [9.0] * 40,
    )
    hass.states.set("select.tallen", "unavailable")
    await controller.tick()
    assert not any(c[0] == "select" for c in hass.services.calls)
    # Netatmo's hourly blip is not logged; a longer outage is.
    assert "Väntar på select.tallen" not in hass.bus.messages
    clock[0] = NOW + timedelta(minutes=16)
    await controller.tick()
    assert "Väntar på select.tallen" in hass.bus.messages


@pytest.mark.asyncio
async def test_battery_discharge_makes_pump_electricity_cheaper() -> None:
    controller, _, _ = make_controller(
        {"heating_control_enabled": True, "heating_battery_aware": True}, [4.0] * 16,
    )
    action = SimpleNamespace(
        start=NOW, end=NOW + timedelta(hours=1), direction=SimpleNamespace(value="discharge"),
        reference_price_sek_per_kwh=1.5,
    )
    controller.runtime.price_optimization_controller = SimpleNamespace(
        created_actions={}, plan=SimpleNamespace(actions=(action,)))
    await controller.tick()
    assert controller.decision is not None and controller.decision.pump_cheaper
    assert "från batteriet" in controller.decision.ac_reason
    assert controller.slots[0].battery and not controller.slots[4].battery


@pytest.mark.asyncio
async def test_load_balancing_keeps_the_pump_off_near_the_fuse() -> None:
    controller, hass, clock = make_controller(
        {"heating_control_enabled": True, "heating_live_control": True,
         "heating_load_balancing_enabled": True}, [1.0] * 16,
    )
    controller.runtime.entry.options["load_balancing_observation"] = {"fuse_l1": 20, "fuse_l2": 20,
                                                          "fuse_l3": 20, "margin_a": 2}
    samples = tuple(
        PhaseSample(current_a=c, voltage_v=230.0, grid_power_w=c * 230, battery_power_w=0.0)
        for c in (14.0, 5.0, 5.0)
    )
    controller.runtime.load_balancing_observer = SimpleNamespace(
        samples=samples, snapshot={"observed_at": NOW.isoformat()})
    await controller.tick()
    assert hass.services.calls == []
    assert controller.headroom_a == pytest.approx(4.0)


@pytest.mark.asyncio
async def test_schedule_change_is_given_time_to_show() -> None:
    controller, hass, clock = make_controller(
        {"heating_control_enabled": True, "heating_live_control": True}, [9.0] * 40,
    )
    await controller.tick()
    assert ("select", "select_option",
            {"entity_id": "select.tallen", "option": "Standard"}) in hass.services.calls
    # Netatmo still shows Svalt a minute later, and blips back from unavailable.
    clock[0] = NOW + timedelta(minutes=1)
    hass.states.set("select.tallen", "Svalt", changed=clock[0],
                    options=["Standard", "Svalt", "No Heating", "Work"])
    hass.services.calls.clear()
    await controller.tick()
    assert hass.services.calls == []
    assert controller.schedule_override_until is None
    assert not any(m.startswith("Väntar med byte") for m in hass.bus.messages)
    clock[0] = NOW + timedelta(minutes=2)
    hass.states.set("select.tallen", "Standard", changed=clock[0],
                    options=["Standard", "Svalt", "No Heating", "Work"])
    await controller.tick()
    assert hass.services.calls == [] and controller.status == "active"
