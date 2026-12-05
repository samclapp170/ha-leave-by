"""The public page a friend opens from a share link.

Anyone holding the link can read it, so it only ever shows a timer's label,
its state and the time left. Unknown, revoked and expired links all answer
with the same 404.
"""

from __future__ import annotations

import html
from http import HTTPStatus

from aiohttp import web
from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .logic import STYLE_CLOCK, format_countdown
from .share import STATE_DONE, STATE_PAUSED, STATE_RUNNING, STATE_STOPPED, Share, ShareManager

URL = "/api/leave_by/share/{name}"

HEADERS = {
    "X-Robots-Tag": "noindex",
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
}
PAGE_HEADERS = {
    **HEADERS,
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'unsafe-inline'; "
        "style-src 'unsafe-inline'; connect-src 'self'"
    ),
}

STATE_TEXT = {
    STATE_RUNNING: "",
    STATE_PAUSED: "Paused",
    STATE_DONE: "Done",
    STATE_STOPPED: "Stopped",
}


def find_share(hass: HomeAssistant, token: str) -> tuple[ShareManager, Share] | None:
    """Look a token up across every Leave By tracker."""
    found: tuple[ShareManager, Share] | None = None
    for entry in hass.config_entries.async_entries(DOMAIN):
        coordinator = getattr(entry, "runtime_data", None)
        if coordinator is None:
            continue
        manager = coordinator.timers.shares
        share = manager.lookup(token)
        if share is not None:
            found = (manager, share)
    return found


def _not_found() -> web.Response:
    return web.Response(
        status=HTTPStatus.NOT_FOUND, text="Not found", content_type="text/plain", headers=HEADERS
    )


class ShareView(HomeAssistantView):
    """`/api/leave_by/share/<token>` is the page; `<token>.json` is its data."""

    url = URL
    name = "api:leave_by:share"
    requires_auth = False

    async def get(self, request: web.Request, name: str) -> web.Response:
        as_json = name.endswith(".json")
        token = name[: -len(".json")] if as_json else name
        hass: HomeAssistant = request.app["hass"]
        match = find_share(hass, token)
        if match is None:
            return _not_found()
        manager, share = match
        data = manager.payload(share, dt_util.utcnow())
        if as_json:
            return self.json(data, headers=HEADERS)
        return web.Response(
            text=render_page(data), content_type="text/html", headers=PAGE_HEADERS
        )


def render_page(data: dict) -> str:
    """The self-contained page. The label is escaped; nothing is loaded from elsewhere."""
    return (
        PAGE.replace("__LABEL__", html.escape(data["label"]))
        .replace("__COUNTDOWN__", format_countdown(data["remaining_seconds"], STYLE_CLOCK) or "")
        .replace("__STATE__", STATE_TEXT.get(data["state"], ""))
    )


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>__LABEL__ · Leave By</title>
<style>
  :root { color-scheme: dark; }
  body { margin: 0; min-height: 100vh; display: grid; place-items: center; background: #0f2235; color: #f3efe6;
         font-family: "Instrument Sans", system-ui, -apple-system, "Segoe UI", sans-serif; }
  main { text-align: center; padding: 32px; }
  h1 { font-family: "Bricolage Grotesque", "Avenir Next", system-ui, sans-serif; font-weight: 600;
       font-size: 24px; line-height: 28px; margin: 0 0 16px; overflow-wrap: anywhere; }
  .time { font-family: "IBM Plex Mono", ui-monospace, "SF Mono", Menlo, monospace; font-weight: 500;
          font-size: clamp(56px, 18vw, 88px); line-height: 1; letter-spacing: -2px; color: #f5a623;
          font-variant-numeric: tabular-nums; }
  .note { min-height: 24px; margin: 16px 0 0; font-size: 16px; line-height: 24px; }
  .foot { margin-top: 32px; font-size: 12px; line-height: 16px; color: #a3adb8; }
</style>
</head>
<body>
<main>
  <h1 id="label">__LABEL__</h1>
  <div class="time" id="time" role="timer">__COUNTDOWN__</div>
  <p class="note" id="note" aria-live="polite">__STATE__</p>
  <p class="foot">Shared with Leave By</p>
</main>
<script>
(function () {
  var url = location.pathname + ".json";
  var offset = 0, endsAt = null, state = "running", remaining = 0, live = true;
  var timeEl = document.getElementById("time");
  var noteEl = document.getElementById("note");
  var words = { paused: "Paused", done: "Done", stopped: "Stopped" };
  function pad(n) { return n < 10 ? "0" + n : "" + n; }
  function clock(s) {
    var h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60;
    return h > 0 ? h + ":" + pad(m) + ":" + pad(x) : pad(m) + ":" + pad(x);
  }
  function paint() {
    var left = remaining;
    if (state === "running" && endsAt !== null) {
      left = Math.max(0, Math.ceil((endsAt - (Date.now() + offset)) / 1000));
    }
    timeEl.textContent = clock(left);
    if (state === "running") {
      noteEl.textContent = left === 0 ? "Done" : "Ends at " + new Date(endsAt).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
    } else {
      noteEl.textContent = words[state] || "";
    }
  }
  function sync() {
    if (!live) { return; }
    fetch(url, { cache: "no-store" }).then(function (r) {
      if (r.status === 404) { live = false; noteEl.textContent = "This timer link is no longer active."; return null; }
      return r.ok ? r.json() : null;
    }).then(function (d) {
      if (!d) { return; }
      offset = Date.parse(d.server_time) - Date.now();
      endsAt = d.ends_at ? Date.parse(d.ends_at) : null;
      state = d.state; remaining = d.remaining_seconds;
      document.getElementById("label").textContent = d.label;
      if (state === "done" || state === "stopped") { live = false; }
      paint();
    }).catch(function () { noteEl.textContent = "Can't reach the timer right now."; });
  }
  setInterval(function () { if (live) { paint(); } }, 1000);
  setInterval(sync, 15000);
  sync();
})();
</script>
</body>
</html>
"""
