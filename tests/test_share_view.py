"""The public share page and its data endpoint."""

from __future__ import annotations

import re

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.leave_by.const import DOMAIN

from .test_share import _ready, _start
from .test_timers import _advance

BASE = "/api/leave_by/share"
HEADERS = {
    "X-Robots-Tag": "noindex",
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
}


async def _shared(hass: HomeAssistant, label: str = "Roast", minutes: int = 10):
    entry, timers = await _ready(hass)
    await _start(hass, label, minutes=minutes)
    share = await timers.shares.async_share(timers.soonest())
    return entry, timers, share


async def test_page_shows_label_and_countdown_only(
    hass: HomeAssistant, hass_client_no_auth, freezer
) -> None:
    entry, timers, share = await _shared(hass)
    client = await hass_client_no_auth()
    resp = await client.get(f"{BASE}/{share.token}")
    assert resp.status == 200
    assert resp.content_type == "text/html"
    body = await resp.text()
    assert "Roast" in body
    assert "10:00" in body
    for secret in (entry.entry_id, share.timer_id, "calendar.test", "1 Main St", "light.", "media_player."):
        assert secret not in body


async def test_json_matches_payload(hass: HomeAssistant, hass_client_no_auth, freezer) -> None:
    _entry, timers, share = await _shared(hass)
    client = await hass_client_no_auth()
    resp = await client.get(f"{BASE}/{share.token}.json")
    assert resp.status == 200
    assert resp.content_type == "application/json"
    assert await resp.json() == timers.shares.payload(share, dt_util.utcnow())


async def test_security_headers_present(hass: HomeAssistant, hass_client_no_auth) -> None:
    _entry, _timers, share = await _shared(hass)
    client = await hass_client_no_auth()
    for path in (f"{BASE}/{share.token}", f"{BASE}/{share.token}.json", f"{BASE}/nope"):
        resp = await client.get(path)
        for name, value in HEADERS.items():
            assert resp.headers.get(name) == value, (path, name)


async def test_unknown_revoked_and_expired_404_are_identical(
    hass: HomeAssistant, hass_client_no_auth, freezer
) -> None:
    _entry, timers, share = await _shared(hass, minutes=1)
    revoked = await timers.shares.async_share(
        (await _start_second(hass, timers))
    )
    client = await hass_client_no_auth()
    await timers.shares.async_revoke("Other")
    await _advance(hass, freezer, minutes=1, seconds=1)
    await _advance(hass, freezer, minutes=11)  # past the 10-minute linger

    seen = []
    for token in ("never-issued-token", revoked.token, share.token):
        for suffix in ("", ".json"):
            resp = await client.get(f"{BASE}/{token}{suffix}")
            seen.append((resp.status, resp.content_type, await resp.text()))
    assert len(set(seen)) == 1
    assert seen[0][0] == 404


async def _start_second(hass: HomeAssistant, timers):
    await _start(hass, "Other", minutes=30)
    return timers._find("Other", running=True)


async def test_label_is_escaped(hass: HomeAssistant, hass_client_no_auth) -> None:
    evil = '<script>alert(1)</script>"&'
    _entry, _timers, share = await _shared(hass, label=evil)
    client = await hass_client_no_auth()
    body = await (await client.get(f"{BASE}/{share.token}")).text()
    assert evil not in body
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in body


async def test_page_uses_server_time_not_client_clock(
    hass: HomeAssistant, hass_client_no_auth
) -> None:
    _entry, _timers, share = await _shared(hass)
    client = await hass_client_no_auth()
    data = await (await client.get(f"{BASE}/{share.token}.json")).json()
    assert data["server_time"] and data["ends_at"]
    body = await (await client.get(f"{BASE}/{share.token}")).text()
    assert "server_time" in body and "ends_at" in body


async def test_no_external_resources(hass: HomeAssistant, hass_client_no_auth) -> None:
    _entry, _timers, share = await _shared(hass)
    client = await hass_client_no_auth()
    body = await (await client.get(f"{BASE}/{share.token}")).text()
    assert not re.search(r"https?://", body)
    assert not re.search(r'<(script|link|img|iframe)[^>]+(src|href)=', body)


async def test_page_is_seeded_from_the_server(hass: HomeAssistant, hass_client_no_auth) -> None:
    _entry, _timers, share = await _shared(hass)
    client = await hass_client_no_auth()
    body = await (await client.get(f"{BASE}/{share.token}")).text()
    assert 'data-state="running"' in body
    assert 'data-remaining="600"' in body
    assert re.search(r'data-ends-at="[^"]+"', body)
    assert re.search(r'data-server-time="[^"]+"', body)


async def test_not_ready_answers_503_not_404(hass: HomeAssistant, hass_client_no_auth) -> None:
    entry, _timers, share = await _shared(hass)
    client = await hass_client_no_auth()
    await hass.config_entries.async_unload(entry.entry_id)
    seen = set()
    for token in (share.token, "never-issued-token"):
        for suffix in ("", ".json"):
            resp = await client.get(f"{BASE}/{token}{suffix}")
            seen.add((resp.status, await resp.text()))
            assert resp.headers.get("Retry-After")
    assert len(seen) == 1 and next(iter(seen))[0] == 503

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert (await client.get(f"{BASE}/{share.token}")).status == 200
