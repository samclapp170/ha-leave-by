"""Sharing a timer with a friend: share links, lifecycle and persistence."""

from __future__ import annotations

import re

import pytest
from homeassistant.components import persistent_notification
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util

from custom_components.leave_by.const import DOMAIN

from .test_timers import ALERT_OPTS, _advance, _entry, _mock_alert_services, _setup


async def _start(hass: HomeAssistant, label: str, **duration) -> None:
    await hass.services.async_call(
        DOMAIN, "start_timer", {"label": label, "duration": duration}, blocking=True
    )


async def _ready(hass: HomeAssistant):
    """A loaded tracker with its alert services mocked; returns (entry, timers)."""
    _mock_alert_services(hass)
    entry = _entry(**ALERT_OPTS)
    await _setup(hass, entry)
    return entry, entry.runtime_data.timers


async def test_share_is_idempotent_per_timer(hass: HomeAssistant) -> None:
    _entry_, timers = await _ready(hass)
    await _start(hass, "Roast", minutes=30)
    item = timers.soonest()
    first = await timers.shares.async_share(item)
    second = await timers.shares.async_share(item)
    assert first.token == second.token
    assert len(timers.shares.shares) == 1


async def test_token_is_long_and_url_safe(hass: HomeAssistant) -> None:
    _entry_, timers = await _ready(hass)
    await _start(hass, "Roast", minutes=30)
    share = await timers.shares.async_share(timers.soonest())
    assert len(share.token) >= 32
    assert re.fullmatch(r"[A-Za-z0-9_-]+", share.token)


async def test_lookup_rejects_unknown_token(hass: HomeAssistant) -> None:
    _entry_, timers = await _ready(hass)
    await _start(hass, "Roast", minutes=30)
    share = await timers.shares.async_share(timers.soonest())
    assert timers.shares.lookup(share.token) is share
    assert timers.shares.lookup("not-a-real-token") is None
    assert timers.shares.lookup("") is None


async def test_payload_running_paused_and_resumed(hass: HomeAssistant, freezer) -> None:
    _entry_, timers = await _ready(hass)
    await _start(hass, "Roast", minutes=10)
    share = await timers.shares.async_share(timers.soonest())

    data = timers.shares.payload(share, dt_util.utcnow())
    assert data["label"] == "Roast"
    assert data["state"] == "running"
    assert data["remaining_seconds"] == 600
    assert data["ends_at"] is not None
    assert data["server_time"] == dt_util.utcnow().isoformat()

    await _advance(hass, freezer, minutes=4)
    await hass.services.async_call(DOMAIN, "pause_timer", {"label": "Roast"}, blocking=True)
    data = timers.shares.payload(share, dt_util.utcnow())
    assert data["state"] == "paused"
    assert data["remaining_seconds"] == 360
    assert data["ends_at"] is None

    await _advance(hass, freezer, minutes=20)  # paused time does not count down
    await hass.services.async_call(DOMAIN, "resume_timer", {"label": "Roast"}, blocking=True)
    data = timers.shares.payload(share, dt_util.utcnow())
    assert data["state"] == "running"
    assert data["remaining_seconds"] == 360


async def test_finished_timer_shows_done_then_expires(hass: HomeAssistant, freezer) -> None:
    _entry_, timers = await _ready(hass)
    await _start(hass, "Tea", minutes=1)
    share = await timers.shares.async_share(timers.soonest())

    await _advance(hass, freezer, minutes=1, seconds=1)
    found = timers.shares.lookup(share.token)
    assert found is not None
    data = timers.shares.payload(found, dt_util.utcnow())
    assert data["state"] == "done"
    assert data["remaining_seconds"] == 0

    await _advance(hass, freezer, minutes=9)
    assert timers.shares.lookup(share.token) is not None

    await _advance(hass, freezer, minutes=2)
    assert timers.shares.lookup(share.token) is None
    assert timers.shares.shares == {}


async def test_cancel_shows_stopped(hass: HomeAssistant) -> None:
    _entry_, timers = await _ready(hass)
    await _start(hass, "Roast", minutes=30)
    share = await timers.shares.async_share(timers.soonest())
    await hass.services.async_call(DOMAIN, "cancel_timer", {"label": "Roast"}, blocking=True)
    found = timers.shares.lookup(share.token)
    assert found is not None
    assert timers.shares.payload(found, dt_util.utcnow())["state"] == "stopped"


async def test_revoke_one_and_all(hass: HomeAssistant) -> None:
    _entry_, timers = await _ready(hass)
    await _start(hass, "Roast", minutes=30)
    await _start(hass, "Laundry", minutes=45)
    roast = await timers.shares.async_share(timers._find("Roast", running=True))
    laundry = await timers.shares.async_share(timers._find("Laundry", running=True))

    assert await timers.shares.async_revoke("Roast") == 1
    assert timers.shares.lookup(roast.token) is None
    assert timers.shares.lookup(laundry.token) is laundry
    assert await timers.shares.async_revoke(None, everything=True) == 1
    assert timers.shares.lookup(laundry.token) is None


async def test_share_survives_reload(hass: HomeAssistant) -> None:
    entry, timers = await _ready(hass)
    await _start(hass, "Roast", minutes=30)
    share = await timers.shares.async_share(timers.soonest())

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    reloaded = entry.runtime_data.timers.shares
    found = reloaded.lookup(share.token)
    assert found is not None
    data = reloaded.payload(found, dt_util.utcnow())
    assert data["label"] == "Roast"
    assert data["state"] == "running"
    assert 29 * 60 <= data["remaining_seconds"] <= 30 * 60


async def _share_call(hass: HomeAssistant, **data):
    return await hass.services.async_call(
        DOMAIN, "share_timer", data, blocking=True, return_response=True
    )


async def test_share_timer_returns_external_url_link(hass: HomeAssistant) -> None:
    hass.config.external_url = "https://ha.example.com"
    _entry, timers = await _ready(hass)
    await _start(hass, "Roast", minutes=30)
    result = await _share_call(hass, label="Roast")
    token = next(iter(timers.shares.shares))
    assert result == {
        "url": f"https://ha.example.com/api/leave_by/share/{token}",
        "label": "Roast",
    }


async def test_share_timer_without_external_url_fails_clearly(hass: HomeAssistant) -> None:
    _entry, timers = await _ready(hass)
    await _start(hass, "Roast", minutes=30)
    with pytest.raises(ServiceValidationError, match="reachable from outside"):
        await _share_call(hass, label="Roast")
    assert timers.shares.shares == {}


async def test_share_timer_posts_persistent_notification(hass: HomeAssistant) -> None:
    hass.config.external_url = "https://ha.example.com"
    seen = []
    persistent_notification.async_register_callback(
        hass, lambda update_type, notifications: seen.append(notifications)
    )
    _entry, _timers = await _ready(hass)
    await _start(hass, "Roast", minutes=30)
    result = await _share_call(hass, label="Roast")
    await hass.async_block_till_done()
    messages = [n["message"] for batch in seen for n in batch.values()]
    assert any(result["url"] in m for m in messages)


async def test_stop_sharing_revokes_link(hass: HomeAssistant, hass_client_no_auth) -> None:
    hass.config.external_url = "https://ha.example.com"
    _entry, _timers = await _ready(hass)
    await _start(hass, "Roast", minutes=30)
    result = await _share_call(hass, label="Roast")
    path = result["url"].removeprefix("https://ha.example.com")
    client = await hass_client_no_auth()
    assert (await client.get(path)).status == 200
    await hass.services.async_call(DOMAIN, "stop_sharing", {"label": "Roast"}, blocking=True)
    assert (await client.get(path)).status == 404


async def test_share_needs_label_when_several_timers_run(hass: HomeAssistant) -> None:
    hass.config.external_url = "https://ha.example.com"
    _entry, _timers = await _ready(hass)
    await _start(hass, "Roast", minutes=30)
    await _start(hass, "Laundry", minutes=45)
    with pytest.raises(ServiceValidationError, match="which one"):
        await _share_call(hass)
    result = await _share_call(hass, label="Laundry")
    assert result["label"] == "Laundry"


async def test_share_timer_works_without_asking_for_a_response(hass: HomeAssistant) -> None:
    hass.config.external_url = "https://ha.example.com"
    seen = []
    persistent_notification.async_register_callback(
        hass, lambda update_type, notifications: seen.append(notifications)
    )
    _entry, timers = await _ready(hass)
    await _start(hass, "Roast", minutes=30)
    # A script or dashboard button calls the action without a response variable.
    await hass.services.async_call(DOMAIN, "share_timer", {"label": "Roast"}, blocking=True)
    await hass.async_block_till_done()
    assert len(timers.shares.shares) == 1
    assert seen
