# Share a timer with a friend: design

## Intent
Sam wants to give a friend a link that shows one of his running Leave By timers as a live countdown, so the friend knows when it ends. Home Assistant serves the page itself, so there is nothing else to run. It works whenever Sam's Home Assistant is reachable from the internet.

## Goals
- One action creates a private link for a running timer; the friend opens it in any browser, with no login and no app.
- The page shows only the timer's label and a countdown that ticks in the browser, plus "Done" or "Paused" when that applies.
- The link can be turned off at any time, and stops working on its own shortly after the timer ends.
- The page follows the Leave By brand (night panel, amber, IBM Plex Mono stack, no emoji, no exclamation marks).

## Non-goals
- No notifications to the friend (a live view was chosen over a message).
- Leave By event countdowns are not shared in this version, only timers. This is my call; it can be extended later.
- No hosted relay and no guest logins (approaches B and C were rejected).

## Anti-goals
- The page must never reveal an address, event name, calendar, entity id or any other Home Assistant detail.
- A guessable or enumerable link counts as a failure even if everything else works.

## Approaches considered
A. Link served by Home Assistant (chosen by Sam): private tokenized URL on his own Home Assistant. No new infrastructure; needs external reachability.
B. Hosted relay: keeps Home Assistant unexposed but adds a second system outside HACS.
C. Guest login: most secure, but not a simple link.

## Design
- **Action `leave_by.share_timer`**: takes an optional timer label (required only when several timers run). It returns the share URL in the action response and also posts it as a persistent notification so it is easy to copy. Sharing the same timer again returns the same link.
- **Action `leave_by.stop_sharing`**: revokes the link for one timer, or all links.
- **Link format**: `<external URL>/api/leave_by/share/<token>` serves the page; `.../<token>.json` serves the data. The token is 24 random bytes (`secrets.token_urlsafe`). Tokens are compared in constant time. Unknown, revoked and expired tokens all return the same 404.
- **External URL**: taken from Home Assistant's external URL setting. If none is set, the action fails with a clear message saying the share link needs Home Assistant to be reachable from outside.
- **Data**: the JSON holds the label, the end time, the remaining seconds, whether it is paused, and the server time. The page ticks locally and re-syncs every 15 seconds so a drifting phone clock does not matter.
- **Lifetime**: a link is valid while its timer exists, shows "Done" for 10 minutes after the timer ends, then returns 404 and is deleted. Links are stored with the timers, so they survive restarts.
- **Headers**: `noindex`, no caching, `Referrer-Policy: no-referrer`. The page loads no external fonts, scripts or images.
- **Ships as v0.3.0**, together with the branding changes already in PR #4, because Sam asked for sharing before the release. This is my call; the alternative is releasing v0.2.1 first.

## Left to the builder
Exact page layout within the brand rules, response wording, translations for the new actions, and tests (token never leaks details, expiry, revoke, restart persistence, 404 uniformity).
