# Share a Timer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let Sam give a friend a private link that shows one running timer as a live countdown, served by his own Home Assistant.

**Architecture:** A `ShareManager` (one per tracker, owned by `TimerManager`) stores share tokens beside the timers. One global `HomeAssistantView` pair (page and JSON, `requires_auth = False`) looks a token up across trackers and renders only label and countdown. Two new actions create and revoke links.

**Tech Stack:** Home Assistant custom integration, aiohttp views, `homeassistant.helpers.storage.Store`, pytest-homeassistant-custom-component.

**Spec:** `docs/superpowers/specs/2026-12-03-share-timer-design.md`

## Global Constraints

- Link: `<external URL>/api/leave_by/share/<token>` is the page; `<token>.json` is the data.
- Token: `secrets.token_urlsafe(24)`, compared with `hmac.compare_digest`; unknown, revoked and expired tokens all return the same 404.
- Lifetime: valid while the timer exists; shows "Done" (or "Stopped" if cancelled) for 10 minutes after it ends, then 404 and the record is deleted. Links persist across restarts.
- Page shows only the timer label, the countdown, and Done / Paused / Stopped. No address, entity id, event name or calendar. Headers: `X-Robots-Tag: noindex`, `Cache-Control: no-store`, `Referrer-Policy: no-referrer`. No external fonts, scripts or images.
- Brand copy: product is "Leave By"; no exclamation marks, no emoji; countdown in a mono stack (`"IBM Plex Mono", ui-monospace, Menlo, monospace`) on `#0f2235` with `#f3efe6` text and `#f5a623` accent.
- Missing external URL: the action fails with a clear message that sharing needs Home Assistant reachable from outside.
- Ships as 0.3.0 together with PR #4 (branch `branding-v0.2.1`).

## Review Focus

- A label containing `<script>` or quotes must be escaped in the page and JSON-safe (most likely to bite).
- A friend's device clock that is minutes off must not change the countdown (use server time from the JSON).
- Home Assistant restarting mid-timer must keep the same link and the right remaining time.
- Pausing and resuming a shared timer must show "Paused" and then continue from the right time.
- A revoked, expired and never-issued token must give byte-identical 404s.

---

### Task 1: ShareManager (storage and lifecycle)

**Files:**
- Create: `custom_components/leave_by/share.py`
- Modify: `custom_components/leave_by/timers.py` (create `self.shares = ShareManager(self)` in `TimerManager.__init__`; call `await self.shares.async_load()` at the end of `async_load`; call `await self.shares.async_ended(timer_id, "done")` in `_async_finish` and `"stopped"` for each timer in `async_cancel`)
- Test: `tests/test_share.py`

**Interfaces:**
- Produces: `Share(token: str, timer_id: str, label: str, duration: int, ended_at: datetime | None, ended_state: str | None)`
- Produces: `ShareManager.async_share(item: TimerItem) -> Share` (same timer returns the same share)
- Produces: `ShareManager.async_revoke(label: str | None, *, everything: bool = False) -> int`
- Produces: `ShareManager.async_ended(timer_id: str, state: str) -> None`
- Produces: `ShareManager.lookup(token: str) -> Share | None` (constant-time compare; returns None after the 10-minute window)
- Produces: `ShareManager.payload(share: Share, now: datetime) -> dict` with keys `label`, `state` (`running` | `paused` | `done` | `stopped`), `remaining_seconds`, `ends_at` (ISO or None), `server_time` (ISO)
- Store key: `leave_by.<entry_id>.shares`

- [ ] **Step 1: Write failing tests** in `tests/test_share.py`: `test_share_is_idempotent_per_timer`, `test_token_is_long_and_url_safe` (length >= 32, matches `^[A-Za-z0-9_-]+$`), `test_lookup_rejects_unknown_token`, `test_payload_running_paused_and_resumed`, `test_finished_timer_shows_done_then_expires` (10 minutes, with `async_fire_time_changed`), `test_cancel_shows_stopped`, `test_revoke_one_and_all`, `test_share_survives_reload` (Sam's restart case; same token and remaining time after reloading the config entry).
- [ ] **Step 2: Run** `pytest tests/test_share.py -v`; expect FAIL (module missing).
- [ ] **Step 3: Implement** `share.py` as specified; derive running/paused state live from `TimerManager.timers[timer_id]` while the timer exists; on `async_load`, mark any share whose timer is gone as ended "done" now.
- [ ] **Step 4: Run** the new tests and `pytest -q`; expect all pass.
- [ ] **Step 5: Commit** `feat: store share links for timers`

### Task 2: Share page and data view

**Files:**
- Create: `custom_components/leave_by/share_view.py`
- Modify: `custom_components/leave_by/__init__.py` (in `async_setup`: `hass.http.register_view(ShareJsonView())` and `ShareView()`), `custom_components/leave_by/manifest.json` (add `"http"` to `dependencies`)
- Test: `tests/test_share_view.py`

**Interfaces:**
- Consumes: `ShareManager.lookup`, `ShareManager.payload`
- Produces: `class ShareView(HomeAssistantView)` with `url = "/api/leave_by/share/{token}"`, `name = "api:leave_by:share"`, `requires_auth = False`; `class ShareJsonView(HomeAssistantView)` with `url = "/api/leave_by/share/{token}.json"`
- Produces: `async def find_share(hass: HomeAssistant, token: str) -> tuple[ShareManager, Share] | None` searching every loaded tracker

- [ ] **Step 1: Write failing tests** (use `hass_client_no_auth`): `test_page_shows_label_and_countdown_only` (body contains the label; contains none of the location, calendar entity id or entry id), `test_json_matches_payload`, `test_security_headers_present`, `test_unknown_revoked_and_expired_404_are_identical` (status and body equal), `test_label_is_escaped` (label `<script>alert(1)</script>` appears escaped in HTML), `test_page_uses_server_time_not_client_clock` (the JSON carries `server_time`; the page script computes remaining from `ends_at - server_time`, asserted by checking both fields are present), `test_no_external_resources` (no `http://` or `https://` in `src=`/`href=`).
- [ ] **Step 2: Run** `pytest tests/test_share_view.py -v`; expect FAIL.
- [ ] **Step 3: Implement** both views. The page is one self-contained HTML string, escaped with `html.escape`, with a small script that polls the JSON every 15 seconds and ticks every second from the server-time offset; shows Done, Paused or Stopped text as the state requires; honors `prefers-reduced-motion` (no animation at all in this version).
- [ ] **Step 4: Run** new tests and `pytest -q`; expect all pass.
- [ ] **Step 5: Commit** `feat: serve a read-only share page for timers`

### Task 3: Actions to share and stop sharing

**Files:**
- Modify: `custom_components/leave_by/__init__.py`, `custom_components/leave_by/services.yaml`, `custom_components/leave_by/translations/en.json`
- Test: `tests/test_share.py` (append)

**Interfaces:**
- Consumes: `ShareManager.async_share`, `ShareManager.async_revoke`, `_one(call)`, `TimerManager._find`
- Produces: action `leave_by.share_timer(label: str | None) -> {"url": str, "label": str}` registered with `supports_response=SupportsResponse.ONLY`; action `leave_by.stop_sharing(label: str | None, all: bool = False)`

- [ ] **Step 1: Write failing tests**: `test_share_timer_returns_external_url_link` (set `external_url` in core config; response URL starts with it and ends with the token), `test_share_timer_without_external_url_fails_clearly` (`ServiceValidationError` mentioning "reachable from outside"), `test_share_timer_posts_persistent_notification`, `test_stop_sharing_revokes_link` (page then returns 404), `test_share_needs_label_when_several_timers_run`.
- [ ] **Step 2: Run** the new tests; expect FAIL.
- [ ] **Step 3: Implement** the two actions with `homeassistant.helpers.network.get_url(hass, allow_internal=False, prefer_external=True)`; catch `NoURLAvailableError` and raise `ServiceValidationError`; post a persistent notification with the link; add `services.yaml` entries (`label` text selector; `all` boolean) and English translations for names and descriptions, using Leave By wording.
- [ ] **Step 4: Run** `pytest -q`; expect all pass.
- [ ] **Step 5: Commit** `feat: add share_timer and stop_sharing actions`

### Task 4: Docs, version and branch check

**Files:**
- Modify: `README.md` (a "Share a timer" section: how to run the action, that Home Assistant must be reachable from outside, what the friend sees, how to stop sharing), `CHANGELOG.md` (replace the 0.2.1 heading with 0.3.0 and add the sharing bullets), `custom_components/leave_by/manifest.json` (`"version": "0.3.0"`)
- Test: full suite

- [ ] **Step 1: Make the doc and version edits**; keep README wording to brand rules (Leave By, "you", no exclamation marks).
- [ ] **Step 2: Run** `pytest -q`; expect all pass. Confirm `RELEASING.md` still matches (tag must equal manifest version `0.3.0`).
- [ ] **Step 3: Commit and push** to `branding-v0.2.1`; retitle PR #4 "v0.3.0: Leave By brand, and share a timer" and update its description; wait for Tests, Hassfest and HACS to pass.

## Self-review notes

- Spec coverage: link creation and idempotency (T1, T3); page contents and headers (T2); revoke and expiry (T1, T3); restart persistence (T1); missing external URL (T3); version and docs (T4). No gaps.
- Names checked across tasks: `ShareManager.async_share`, `async_revoke`, `async_ended`, `lookup`, `payload`; `find_share`; actions `share_timer` and `stop_sharing`.
