"""Countdown timers: parsing, running, alerts, persistence."""

from __future__ import annotations

from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.leave_by.const import (
    CONF_LIGHTS,
    CONF_NOTIFY,
    CONF_SPEAKERS,
    CONF_TTS_ENTITY,
    DOMAIN,
    EVENT_TIMER_FINISHED,
)
from custom_components.leave_by.logic import (
    format_duration,
    parse_timer_input,
)

from .common import BASE_DATA, BASE_OPTIONS, register_calendar, route_patch

NY = ZoneInfo("America/New_York")
NOW = datetime(2026, 12, 1, 22, 0, tzinfo=NY)


# ------------------------------------------------------------------ parsing
@pytest.mark.parametrize(
    ("text", "seconds"),
    [
        ("15", 900),
        ("15 min", 900),
        ("15 minutes", 900),
        ("1h30", 5400),
        ("1 hour 30 minutes", 5400),
        ("1:30", 5400),
        ("0:45:00", 2700),
        ("90s", 90),
        ("1.5 hours", 5400),
    ],
)
def test_parse_durations(text: str, seconds: int) -> None:
    request = parse_timer_input(text, NOW)
    assert request.seconds == seconds
    assert request.label == "Timer"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("until 11:00", datetime(2026, 12, 1, 23, 0, tzinfo=NY)),  # tonight, not 11am
        ("until 11", datetime(2026, 12, 1, 23, 0, tzinfo=NY)),
        ("11pm", datetime(2026, 12, 1, 23, 0, tzinfo=NY)),
        ("at 6:30 am", datetime(2026, 12, 2, 6, 30, tzinfo=NY)),
        ("until 21:00", datetime(2026, 12, 2, 21, 0, tzinfo=NY)),  # passed -> tomorrow
        ("by 22:00", datetime(2026, 12, 2, 22, 0, tzinfo=NY)),  # exactly now -> tomorrow
    ],
)
def test_parse_until_times(text: str, expected: datetime) -> None:
    request = parse_timer_input(text, NOW)
    assert request.until == expected
    assert request.seconds is None


def test_parse_label_prefix() -> None:
    request = parse_timer_input("Laundry: 45 min", NOW)
    assert (request.label, request.seconds) == ("Laundry", 2700)
    request = parse_timer_input("Oven: until 22:30", NOW)
    assert (request.label, request.until) == ("Oven", datetime(2026, 12, 1, 22, 30, tzinfo=NY))


@pytest.mark.parametrize("bad", ["", "soon", "5 parsecs", "0", "until 25:00", "until noonish"])
def test_parse_rejects_nonsense(bad: str) -> None:
    with pytest.raises(ValueError):
        parse_timer_input(bad, NOW)


def test_format_duration() -> None:
    assert format_duration(900) == "15 minutes"
    assert format_duration(60) == "1 minute"
    assert format_duration(5400) == "1 hour 30 minutes"
    assert format_duration(45) == "45 seconds"


# ------------------------------------------------------------------ running
def _entry(**opts) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title="Leave By",
        data=dict(BASE_DATA),
        options={**BASE_OPTIONS, **opts},
    )


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    await register_calendar(hass, [])
    entry.add_to_hass(hass)
    with route_patch():
        assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED


async def _advance(hass: HomeAssistant, freezer, **delta) -> None:
    freezer.tick(timedelta(**delta))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


def _state(hass, suffix):
    ids = [s for s in hass.states.async_entity_ids() if s.endswith(suffix)]
    assert ids, f"no entity ending with {suffix}"
    return hass.states.get(ids[0])


ALERT_OPTS = {
    CONF_LIGHTS: ["light.hall"],
    CONF_SPEAKERS: ["media_player.kitchen"],
    CONF_TTS_ENTITY: "tts.test",
    CONF_NOTIFY: ["mobile_app_phone"],
}


def _mock_alert_services(hass):
    """Mock every service the alerts call (a missing one would retry with a real sleep)."""
    return (
        async_mock_service(hass, "light", "turn_on"),
        async_mock_service(hass, "tts", "speak"),
        async_mock_service(hass, "notify", "mobile_app_phone"),
    )


async def test_timer_runs_alerts_and_clears(hass: HomeAssistant, freezer) -> None:
    lights, tts, notify = _mock_alert_services(hass)
    fired = []
    hass.bus.async_listen(EVENT_TIMER_FINISHED, lambda e: fired.append(e))
    await _setup(hass, _entry(**ALERT_OPTS))

    await hass.services.async_call(
        DOMAIN, "start_timer", {"label": "Laundry", "duration": "00:15:00"}, blocking=True
    )
    assert _state(hass, "_next_timer").state == "Laundry"
    assert _state(hass, "_timer_seconds_remaining").state == "900"
    assert _state(hass, "_timer_countdown").state == "15:00"

    await _advance(hass, freezer, minutes=14)
    assert not lights
    await _advance(hass, freezer, minutes=1, seconds=1)

    assert len(lights) == 1 and lights[0].data["rgb_color"] == [239, 106, 26]
    assert len(tts) == 1 and tts[0].data["message"] == "Laundry timer is done."
    assert len(notify) == 1 and notify[0].data["title"] == "Timer: Laundry"
    assert len(fired) == 1 and fired[0].data["label"] == "Laundry"
    assert fired[0].data["duration_seconds"] == 900
    assert _state(hass, "_next_timer").state == "unknown"
    assert _state(hass, "_timer_countdown").state == "No timers"


async def test_until_time_service_and_text_box(hass: HomeAssistant, freezer) -> None:
    lights, _tts, _notify = _mock_alert_services(hass)
    await _setup(hass, _entry(**ALERT_OPTS))
    target = (dt_util.now() + timedelta(minutes=30)).time().replace(microsecond=0)

    await hass.services.async_call(
        DOMAIN, "start_timer", {"label": "Pickup", "until": target.isoformat()}, blocking=True
    )
    remaining = int(_state(hass, "_timer_seconds_remaining").state)
    assert 29 * 60 <= remaining <= 30 * 60

    text = next(s for s in hass.states.async_entity_ids("text") if s.endswith("_quick_timer"))
    await hass.services.async_call(
        "text", "set_value", {"entity_id": text, "value": "Tea: 3 min"}, blocking=True
    )
    assert _state(hass, "_next_timer").state == "Tea"
    assert len(_state(hass, "_next_timer").attributes["timers"]) == 2

    await _advance(hass, freezer, minutes=3, seconds=1)
    assert len(lights) == 1  # Tea only
    await _advance(hass, freezer, minutes=27)
    assert len(lights) == 2  # Pickup


async def test_bad_text_and_missing_arguments_are_rejected(hass: HomeAssistant) -> None:
    await _setup(hass, _entry())
    text = next(s for s in hass.states.async_entity_ids("text") if s.endswith("_quick_timer"))
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "text", "set_value", {"entity_id": text, "value": "banana"}, blocking=True
        )
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "start_timer", {"label": "x"}, blocking=True)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "start_timer",
            {"duration": "00:05:00", "until": "23:00:00"},
            blocking=True,
        )


async def test_pause_resume_cancel(hass: HomeAssistant, freezer) -> None:
    lights, _tts, _notify = _mock_alert_services(hass)
    await _setup(hass, _entry(**ALERT_OPTS))
    for label, minutes in (("A", 10), ("B", 20)):
        await hass.services.async_call(
            DOMAIN, "start_timer", {"label": label, "duration": {"minutes": minutes}}, blocking=True
        )
    # Pause the soonest (A) with 4 minutes gone.
    await _advance(hass, freezer, minutes=4)
    await hass.services.async_call(DOMAIN, "pause_timer", {}, blocking=True)
    assert _state(hass, "_next_timer").state == "B"
    paused = [t for t in _state(hass, "_next_timer").attributes["timers"] if t["paused"]]
    assert paused[0]["label"] == "A" and paused[0]["remaining_seconds"] == 360

    # Paused time does not run down.
    await _advance(hass, freezer, minutes=30)
    assert len(lights) == 1  # only B ended
    await hass.services.async_call(DOMAIN, "resume_timer", {"label": "a"}, blocking=True)
    assert _state(hass, "_next_timer").state == "A"
    await hass.services.async_call(DOMAIN, "cancel_timer", {"label": "A"}, blocking=True)
    await _advance(hass, freezer, minutes=10)
    assert len(lights) == 1  # cancelled: silent
    assert _state(hass, "_next_timer").attributes["count"] == 0

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "cancel_timer", {"label": "nope"}, blocking=True)


async def test_cancel_all(hass: HomeAssistant) -> None:
    await _setup(hass, _entry())
    for minutes in (5, 6, 7):
        await hass.services.async_call(
            DOMAIN, "start_timer", {"duration": {"minutes": minutes}}, blocking=True
        )
    assert _state(hass, "_next_timer").attributes["count"] == 3
    await hass.services.async_call(DOMAIN, "cancel_timer", {"all": True}, blocking=True)
    assert _state(hass, "_next_timer").attributes["count"] == 0


async def test_timers_survive_restart_and_stale_ones_are_dropped(
    hass: HomeAssistant, freezer
) -> None:
    lights, _tts, _notify = _mock_alert_services(hass)
    entry = _entry(**ALERT_OPTS)
    await _setup(hass, entry)
    await hass.services.async_call(
        DOMAIN, "start_timer", {"label": "Roast", "duration": {"minutes": 30}}, blocking=True
    )
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert _state(hass, "_next_timer").state == "Roast"
    assert 29 * 60 <= int(_state(hass, "_timer_seconds_remaining").state) <= 30 * 60

    # Ends while "offline" and comes back 5 minutes late: still announced.
    await hass.config_entries.async_unload(entry.entry_id)
    freezer.tick(timedelta(minutes=35))
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert len(lights) == 1
    assert _state(hass, "_next_timer").state == "unknown"

    # Ends while offline and comes back an hour late: dropped silently.
    await hass.services.async_call(
        DOMAIN, "start_timer", {"label": "Old", "duration": {"minutes": 5}}, blocking=True
    )
    await hass.config_entries.async_unload(entry.entry_id)
    freezer.tick(timedelta(hours=1))
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert len(lights) == 1
    assert _state(hass, "_next_timer").attributes["count"] == 0


async def test_leave_by_alerts_still_work_with_timers_loaded(hass: HomeAssistant) -> None:
    """Calendar refreshes must not cancel running timers."""
    entry = _entry()
    await _setup(hass, entry)
    await hass.services.async_call(
        DOMAIN, "start_timer", {"duration": {"minutes": 5}}, blocking=True
    )
    with route_patch():
        await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert _state(hass, "_next_timer").attributes["count"] == 1
    assert entry.runtime_data.timers._wakes  # still scheduled
