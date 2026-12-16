"""Battery activity: each change is logged with who caused it and why."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from custom_components.pixiihome_controller.battery_activity import BatteryActivityTracker
from custom_components.pixiihome_controller.scheduler.models import (
    Ownership,
    SchedulerOwnership,
)

NOW = datetime(2026, 10, 21, 16, 0, tzinfo=UTC)


class Telemetry:
    def __init__(self) -> None:
        self.service: Any = 0
        self.meter_w = 500.0

    def value(self, family: str, key: str) -> Any:
        if (family, key) == ("core", "srv_type"):
            return self.service
        if (family, key) == ("meter", "meter_w"):
            return self.meter_w
        return None

    def is_fresh(self, family: str, **_: Any) -> bool:
        return True


def _runtime(schedules: tuple[Any, ...] = ()) -> SimpleNamespace:
    events: list[dict[str, Any]] = []

    def fire(event: str, data: dict[str, Any], **_: Any) -> None:
        if event == "logbook_entry":
            events.append(data)

    hass = SimpleNamespace(bus=SimpleNamespace(async_fire=fire))
    snapshot = SimpleNamespace(schedules=schedules)
    return SimpleNamespace(
        hass=hass,
        serial="234",
        events=events,
        telemetry=Telemetry(),
        battery=SimpleNamespace(power_w=0.0, usable_soc=55.0),
        scheduler_coordinator=SimpleNamespace(last_good_snapshot=snapshot),
        scheduler_ownership=None,
        solar_charging_controller=None,
        adaptive_peak_shaving_controller=None,
        meter_limit_load_balancer=None,
        price_optimization_controller=None,
    )


def _schedule(start: datetime, minutes: int, service: int, label: str | None) -> Any:
    epoch = int(start.timestamp())
    return SimpleNamespace(
        sch_index=7, start_epoch=epoch, end_epoch=epoch + minutes * 60,
        duration_seconds=minutes * 60,
        service_type=service, enabled=True,
        ownership=SchedulerOwnership(Ownership.EXTERNAL, label),
    )


def _tracker(runtime: Any, clock: list[datetime]) -> BatteryActivityTracker:
    return BatteryActivityTracker(runtime, lambda: clock[0])


def test_external_schedule_is_named_as_the_cause() -> None:
    dr = _schedule(NOW - timedelta(minutes=5), 60, 102, "aggregator")
    runtime = _runtime((dr,))
    clock = [NOW]
    tracker = _tracker(runtime, clock)
    tracker.sample()
    assert runtime.events == []  # first sample: idle, nothing to report
    runtime.telemetry.service = 102
    runtime.battery.power_w = -9000.0
    clock[0] += timedelta(seconds=15)
    tracker.sample()
    message = runtime.events[-1]["message"]
    assert "Demand Response (102)" in message
    assert "external schedule (aggregator)" in message
    assert "SOC 55 %" in message
    assert tracker.state().startswith("Discharging")


def test_direction_change_must_hold_before_it_is_logged() -> None:
    runtime = _runtime()
    clock = [NOW]
    tracker = _tracker(runtime, clock)
    tracker.sample()
    runtime.battery.power_w = 3000.0
    for _ in range(4):  # one minute only
        clock[0] += timedelta(seconds=15)
        tracker.sample()
    assert runtime.events == []
    clock[0] += timedelta(minutes=3)
    tracker.sample()
    assert "started charging" in runtime.events[-1]["message"]
    assert "no service running" in runtime.events[-1]["message"]


def test_unknown_service_says_it_was_not_started_here() -> None:
    runtime = _runtime()
    clock = [NOW]
    tracker = _tracker(runtime, clock)
    tracker.sample()
    runtime.telemetry.service = 107
    clock[0] += timedelta(seconds=15)
    tracker.sample()
    assert "not started by this integration" in runtime.events[-1]["message"]
    assert tracker.attributes()["recent"][0]["message"] == runtime.events[-1]["message"]


def test_new_and_removed_external_schedules_are_logged() -> None:
    runtime = _runtime()
    clock = [NOW]
    tracker = _tracker(runtime, clock)
    tracker.sample()
    later = _schedule(NOW + timedelta(hours=2), 60, 102, None)
    runtime.scheduler_coordinator.last_good_snapshot = SimpleNamespace(schedules=(later,))
    clock[0] += timedelta(seconds=15)
    tracker.sample()
    assert "New external schedule" in runtime.events[-1]["message"]
    runtime.scheduler_coordinator.last_good_snapshot = SimpleNamespace(schedules=())
    clock[0] += timedelta(seconds=15)
    tracker.sample()
    assert "removed" in runtime.events[-1]["message"]


def test_fcr_window_shortened_by_price_optimization_is_logged_as_ours() -> None:
    # 14 Dec 2026 our own shortening of FCR-D Down 15:00-00:00 to 19:30-00:00
    # was logged as a new schedule plus one removed "outside this integration".
    full = _schedule(NOW + timedelta(hours=2), 540, 123, None)
    rest = _schedule(NOW + timedelta(hours=6, minutes=30), 270, 123, None)
    runtime = _runtime()
    runtime.scheduler_coordinator.last_good_snapshot = SimpleNamespace(schedules=(full,))
    runtime.price_optimization_controller = SimpleNamespace(
        deleted_external=set(),
        trimmed_external={(7, full.start_epoch): (rest.start_epoch, rest.end_epoch)},
    )
    clock = [NOW]
    tracker = _tracker(runtime, clock)
    tracker.sample()
    runtime.scheduler_coordinator.last_good_snapshot = SimpleNamespace(schedules=(rest,))
    clock[0] += timedelta(seconds=15)
    tracker.sample()
    messages = [event["message"] for event in runtime.events]
    assert not any("New external schedule" in m for m in messages)
    assert not any("External schedule removed" in m for m in messages)
    shortened = "Aggregator schedule shortened by price optimization"
    assert any(m.startswith(shortened) for m in messages)


@pytest.mark.parametrize("lifecycle", ["owned", "provisional", "conflicted", "orphaned"])
def test_our_own_price_schedule_is_not_reported_as_external(lifecycle) -> None:
    # A conflicted record is ours while its removal is checked; its
    # disappearance must not be logged as removed by someone else.
    start = NOW + timedelta(hours=1)
    ours = _schedule(start, 45, 104, None)
    record = SimpleNamespace(
        lifecycle=SimpleNamespace(value=lifecycle),
        owner="automatic_price_optimization",
        service="peakshaving",
        intended_state={"starttime": start.strftime("%Y-%m-%dT%H:%M:%SZ"), "duration": 2700},
    )
    runtime = _runtime()
    runtime.scheduler_ownership = SimpleNamespace(records={1: record})
    clock = [NOW]
    tracker = _tracker(runtime, clock)
    tracker.sample()
    runtime.scheduler_coordinator.last_good_snapshot = SimpleNamespace(schedules=(ours,))
    clock[0] += timedelta(seconds=15)
    tracker.sample()
    runtime.scheduler_coordinator.last_good_snapshot = SimpleNamespace(schedules=())
    clock[0] += timedelta(seconds=15)
    tracker.sample()
    assert runtime.events == []


def test_source_id_names_the_aggregator_when_it_is_the_managed_source() -> None:
    from custom_components.pixiihome_controller.battery_activity import _source_name

    schedule = SimpleNamespace(
        source_id=7, ownership=SchedulerOwnership(Ownership.UNKNOWN, None)
    )
    runtime = SimpleNamespace(price_optimization_controller=None)
    assert _source_name(runtime, schedule) == "external schedule (source 7)"
    runtime.price_optimization_controller = SimpleNamespace(
        config=SimpleNamespace(managed_source_id=7)
    )
    assert _source_name(runtime, schedule) == "aggregator schedule (source 7)"
    schedule = SimpleNamespace(
        source_id=None, ownership=SchedulerOwnership(Ownership.UNKNOWN, None)
    )
    assert _source_name(runtime, schedule) == "schedule of unknown source"


def test_cause_waits_for_the_schedule_list_after_a_start() -> None:
    dr = _schedule(NOW - timedelta(minutes=5), 60, 107, None)
    runtime = _runtime((dr,))
    snapshot = runtime.scheduler_coordinator.last_good_snapshot
    runtime.scheduler_coordinator.last_good_snapshot = None
    runtime.telemetry.service = 107
    clock = [NOW]
    tracker = _tracker(runtime, clock)
    tracker.sample()
    assert runtime.events == []  # no "not started by this integration" guess
    runtime.scheduler_coordinator.last_good_snapshot = snapshot
    clock[0] += timedelta(seconds=15)
    tracker.sample()
    assert "not started by this integration" not in runtime.events[-1]["message"]
    assert "Target SoC" in runtime.events[-1]["message"]


def test_aggregator_schedule_is_never_called_this_integration() -> None:
    target = _schedule(NOW - timedelta(minutes=5), 60, 107, None)
    target.source_id = 7
    target.ownership = SchedulerOwnership(Ownership.UNKNOWN, None)
    runtime = _runtime((target,))
    runtime.price_optimization_controller = SimpleNamespace(
        config=SimpleNamespace(managed_source_id=7)
    )
    clock = [NOW]
    tracker = _tracker(runtime, clock)
    tracker.sample()
    runtime.telemetry.service = 107
    runtime.battery.power_w = 3000.0
    clock[0] += timedelta(seconds=15)
    tracker.sample()
    assert "aggregator schedule (source 7)" in runtime.events[-1]["message"]
    why = tracker._why()
    assert "(this integration)" not in why
    assert "not created by this integration" in why

def test_opposite_direction_during_our_own_schedule_is_not_called_ours() -> None:
    # 12 Nov 07:50: during our Demand Response charge 07:45-08:00 the battery
    # discharged 9.3 kW to the grid for five minutes (the aggregator's command
    # has the same service number). It was logged as price optimization.
    start = NOW - timedelta(minutes=5)
    record = SimpleNamespace(
        lifecycle=SimpleNamespace(value="owned"),
        owner="automatic_price_optimization",
        service="demandresponse",
        intended_state={"starttime": start.strftime("%Y-%m-%dT%H:%M:%SZ"), "duration": 900,
                        "values": {"pacref": 9300.0}},
    )
    runtime = _runtime()
    runtime.scheduler_ownership = SimpleNamespace(records={1: record})
    clock = [NOW]
    tracker = _tracker(runtime, clock)
    tracker.sample()
    runtime.telemetry.service = 102
    runtime.battery.power_w = 8900.0
    clock[0] += timedelta(seconds=15)
    tracker.sample()
    assert tracker.state() == "Charging – price optimization"
    runtime.battery.power_w = -9300.0
    clock[0] += timedelta(seconds=15)
    tracker.sample()
    clock[0] += timedelta(minutes=3)
    tracker.sample()
    assert tracker.state() == "Discharging – not started by this integration"
    message = runtime.events[-1]["message"]
    assert "started discharging" in message and "overrides it" in message
    assert "price optimization schedule" in message
    # Back to our charge: it is ours again.
    runtime.battery.power_w = 8900.0
    clock[0] += timedelta(seconds=15)
    tracker.sample()
    clock[0] += timedelta(minutes=3)
    tracker.sample()
    assert tracker.state() == "Charging – price optimization"


def test_attribution_separates_our_schedules_from_the_aggregator() -> None:
    fcr = _schedule(NOW - timedelta(minutes=5), 540, 123, "aggregator")
    runtime = _runtime((fcr,))
    clock = [NOW]
    tracker = _tracker(runtime, clock)
    tracker.sample()
    assert tracker.attribution() == "idle"
    runtime.telemetry.service = 123
    clock[0] += timedelta(seconds=15)
    tracker.sample()
    assert tracker.attribution() == "external"
    runtime.solar_charging_controller = SimpleNamespace(
        owns_live_lease=lambda: True, potential_surplus_w=2000.0
    )
    runtime.telemetry.service = 105
    clock[0] += timedelta(seconds=15)
    tracker.sample()
    assert tracker.attribution() == "integration"


def test_recent_log_lines_are_not_recorded_in_history() -> None:
    from custom_components.pixiihome_controller.sensor import PixiiBatteryActivitySensor

    assert "recent" in PixiiBatteryActivitySensor._unrecorded_attributes
