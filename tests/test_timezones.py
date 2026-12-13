"""Events saved in another time zone (e.g. a copied GMT invite) and Reset."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from homeassistant.components.calendar import CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.leave_by.const import CONF_BUFFER_MINUTES, DOMAIN

from .common import BASE_DATA, BASE_OPTIONS, CAL, register_calendar, route_patch

NY = ZoneInfo("America/New_York")


def _entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title="Leave By",
        data=dict(BASE_DATA),
        options={**BASE_OPTIONS, CONF_BUFFER_MINUTES: 0},
    )


def _state(hass, suffix):
    ids = [s for s in hass.states.async_entity_ids() if s.endswith(suffix)]
    assert ids, f"no entity ending with {suffix}"
    return hass.states.get(ids[0])


async def _setup(hass: HomeAssistant, events: list[CalendarEvent]) -> MockConfigEntry:
    await hass.config.async_set_time_zone("America/New_York")
    await register_calendar(hass, events)
    entry = _entry()
    entry.add_to_hass(hass)
    with route_patch(20):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry


def _event_in(tz, minutes: int, summary="Party") -> CalendarEvent:
    start = (dt_util.utcnow() + timedelta(minutes=minutes)).replace(microsecond=0).astimezone(tz)
    return CalendarEvent(
        start=start, end=start + timedelta(hours=1), summary=summary, location="1 Main St"
    )


async def test_event_saved_in_utc_counts_from_the_right_moment(hass: HomeAssistant) -> None:
    """An invite stored in GMT/UTC leaves at the same moment as a local one."""
    ev = _event_in(UTC, 120)
    await _setup(hass, [ev])

    leave_by = dt_util.parse_datetime(_state(hass, "sensor.leave_by_leave_by").state)
    assert leave_by == ev.start - timedelta(minutes=20)
    remaining = int(_state(hass, "_seconds_remaining").state)
    assert 99 * 60 <= remaining <= 100 * 60


async def test_times_shown_in_home_assistant_time_zone(hass: HomeAssistant) -> None:
    """Attributes and the upcoming list show Eastern time, not GMT."""
    ev = _event_in(UTC, 120)
    await _setup(hass, [ev, _event_in(UTC, 300, "Later")])

    attrs = _state(hass, "_next_event").attributes
    start = datetime.fromisoformat(attrs["event_start"])
    assert start == ev.start
    assert start.utcoffset() == ev.start.astimezone(NY).utcoffset()
    assert start.hour == ev.start.astimezone(NY).hour
    assert not attrs["leave_by"].endswith("+00:00")
    for item in attrs["upcoming"]:
        assert not item["event_start"].endswith("+00:00")


async def test_floating_time_means_local_wall_clock(hass: HomeAssistant) -> None:
    """A start with no zone at all is read as Home Assistant's local time."""
    entry = await _setup(hass, [])
    coordinator = entry.runtime_data
    now = dt_util.utcnow()
    local = (now + timedelta(hours=2)).astimezone(NY).replace(tzinfo=None, microsecond=0)
    ev = coordinator._parse_event(
        CAL,
        {"start": local.isoformat(), "summary": "Floating", "location": "1 Main St"},
        now,
        now + timedelta(hours=12),
    )
    assert ev is not None
    assert ev.start == local.replace(tzinfo=NY).astimezone(UTC)


async def test_reset_button_rereads_calendar_and_travel(hass: HomeAssistant) -> None:
    """Reset forgets cached travel times, so the next read asks Google again."""
    entry = await _setup(hass, [_event_in(NY, 120)])
    assert float(_state(hass, "_travel_time").state) == 20.0

    button = next(s for s in hass.states.async_entity_ids("button") if s.endswith("_reset"))
    with route_patch(35):
        await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)
        await hass.async_block_till_done()

    assert float(_state(hass, "_travel_time").state) == 35.0
    assert entry.runtime_data._travel_cache
