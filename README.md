<p align="center"><img src="https://raw.githubusercontent.com/samclapp170/ha-leave-by/main/brand/leave-by-mark.svg" width="96" height="96" alt="Leave By"></p>

# Leave By for Home Assistant

[![hacs][hacs-badge]][hacs-url] [![Validate][ci-badge]][ci-url] [![Buy Me a Coffee][bmc-badge]][bmc-url]

**Your calendar knows when the event starts. Leave By tells you when to *leave*.**

Leave By watches your calendar for timed events that have a location, asks Google Maps how long the trip will really take, and counts down to the moment you need to head out: event start, minus travel time, minus the time it takes you to get to your car. It can flash lights, speak on speakers and notify your phone, and every part of that is set up through a guided interview (no YAML).

It was built for people who are great at meeting the time they *see* and bad at meeting the time they *need*: an honest, ambient countdown that is hard to talk yourself out of.

## Features

- **Guided setup.** Walks you through getting a Google Maps API key, choosing calendars, your travel mode, the countdown type, and which lights, speakers and phones to use. Every answer can be changed later from **Configure**.
- **Works with any calendar in Home Assistant**: Google Calendar, CalDAV, iCloud, Microsoft 365, Local Calendar, and so on.
- **Real travel time.** Live-traffic driving, walking, cycling or public transit via the Google Routes API.
- **Pick the travel mode per event** with a hashtag in the event title or description: `#transit`, `#drive`, `#walk`, `#bike`.
- **Timetable-aware transit.** Finds a trip that arrives by the event start and works back from when the first vehicle actually boards, minus your walk to the stop.
- **Your own "get to the car" buffer** (5 minutes by default).
- **Up to three alerts per event**: Heads-up, Leave now, Running late. Each has its own light color and spoken message.
- **Alerts fire exactly on time** (not "within the next polling cycle") and **only once per event**, even if Home Assistant restarts.
- **Failure-tolerant.** A flaky speaker or an offline light never blocks the other alerts; announcements retry once.
- **Countdown entities for dashboards and native-app widgets** that tick locally without using Google requests.
- **"Skip current event" button** for the "I'm already in the car" moments.

## Install

### With HACS (recommended)

1. In HACS, open the menu (⋮) → **Custom repositories**.
2. Add `https://github.com/samclapp170/ha-leave-by` with category **Integration**.
3. Install **Leave By**, then **restart Home Assistant**.

### Manually

Copy `custom_components/leave_by` into your Home Assistant `config/custom_components/` folder and restart.

Requires Home Assistant 2025.1 or newer.

## Setup

Go to **Settings → Devices & services → Add integration → Leave By** and answer the interview:

| Step | You choose |
|---|---|
| 1. Google Maps API key | Step-by-step instructions are shown in the dialog. The key is tested when you submit it. |
| 2. Calendars | Which calendar(s) to watch, how far ahead to look (default 4 hours), how often to re-check traffic (default 10 minutes). |
| 3. Your trip | Time to get to your car / out the door, your usual travel mode, whether `#tags` can override it, live traffic, and where trips start (home, a person or device for live location, or a fixed address). |
| 4. The countdown | Count down to **time to leave** or to **event start**; clock (`42:10`) or friendly (`42m`) text; how often the display updates; optionally drive a `timer` helper and an `input_text` helper (see below). |
| 5. Alert timing | Heads-up minutes before leaving (0 = off), and an optional Running late alert. |
| 6. Lights | Which lights to flash, flash length and count, and a color for each alert. |
| 7. Speakers | Which speakers, which text-to-speech service, optional volume, and the message for each alert. |
| 8. Name | Name the tracker and optionally send a test alert right away. |

Lights, speakers and phone notifications are all optional. Skip any you don't have.

### Getting a Google Maps API key

The interview shows these steps with links; they are repeated here for reference.

1. Create a project in the [Google Cloud console](https://console.cloud.google.com/projectcreate).
2. [Set up billing](https://console.cloud.google.com/billing) for it. Google requires a billing account even though there is a monthly free allowance.
3. [Enable the Routes API](https://console.cloud.google.com/apis/library/routes.googleapis.com).
4. Create an API key under [Credentials](https://console.cloud.google.com/apis/credentials).
5. Restrict the key to **Routes API** only. Leave *Application restrictions* on **None** (Home Assistant calls Google from your server and home IP addresses change).
6. Add a [budget alert](https://console.cloud.google.com/billing/budgets) as a safety net.

**Cost.** Leave By makes one Routes request per upcoming event each time it re-checks (every 10 minutes by default), plus one extra when an alert is about to fire so it uses fresh traffic. Live-traffic driving requests are billed at a higher Google rate than basic ones, and Google's free allowance and prices change, so check [Google's pricing page](https://developers.google.com/maps/billing-and-pricing/pricing). To cut usage: lower the look-ahead window, raise the re-check interval, or turn off live traffic.

## Choosing the travel mode for one event

Put a tag in the event's **title** or **description**:

| Tag | Mode |
|---|---|
| `#transit` `#bus` `#train` `#subway` `#metro` `#rail` | Public transit |
| `#drive` `#car` | Driving |
| `#walk` | Walking |
| `#bike` `#cycle` | Cycling |

Example: `Choir rehearsal #transit`. Events without a tag use your usual mode. Turn this off in **Configure → Trip** if you'd rather not use it.

For transit, the leave-by time is the first vehicle's boarding time minus your walk to the stop and your buffer. You'll usually arrive a few minutes early, because Leave By picks a trip that arrives *by* the start time.

## What gets counted

An event is tracked when it:

- has a specific time (all-day events are ignored),
- has a location that isn't just a video-call link (Zoom, Meet, Teams and similar are ignored),
- starts within your look-ahead window.

If a travel time can't be found for an address, the event is skipped and listed in the `skipped_events` attribute of the **Next event** sensor.

Timed events that are passed over because they have no location, or only a video-call link, are listed with the reason in the `ignored_events` attribute, so you can see why an event didn't show up.

### Skipping and undoing

**Skip current event** stops alerts for the event being counted down to. Pressed by accident? **Undo skip** (button) or the `leave_by.restore_events` action brings every skipped event back. The `dismissed_events` attribute lists what is currently skipped.

## Entities

Everything lives on one device per tracker.

| Entity | What it is |
|---|---|
| `sensor.leave_by_next_event` | Name of the event being counted down to. Attributes: location, calendar, start, leave-by, travel mode, travel minutes, upcoming events. |
| `sensor.leave_by_leave_by` | Timestamp of the moment to leave. |
| `sensor.leave_by_event_start` | Timestamp of the event start. |
| `sensor.leave_by_travel_time` | Current travel estimate in minutes (attribute: without traffic). |
| `sensor.leave_by_seconds_remaining` | Seconds until your chosen countdown target. Negative once you are late. |
| `sensor.leave_by_countdown` | The same, as text: `42:10`, `1:05:09`, `-03:12`, or `No trips`. |
| `binary_sensor.leave_by_time_to_leave` | On from the leave-by moment until the event starts. |
| `button.leave_by_send_test_alert` | Runs your lights, speakers and notifications now. |
| `button.leave_by_skip_current_event` | Stops alerting for the current event. |
| `button.leave_by_undo_skip` | Brings back every skipped event. |
| `button.leave_by_refresh_now` | Re-reads calendars and travel times. |
| `button.leave_by_reset` | Starts fresh: forgets cached travel times and re-reads every calendar. Use it if something looks off, e.g. after fixing an event's time. Skips and alerts already sent are kept. |
| `text.leave_by_quick_timer` | Type a timer to start it (see below). |
| `sensor.leave_by_next_timer` | Name of the timer ending soonest; every timer is in its `timers` attribute. |
| `sensor.leave_by_timer_seconds_remaining` | Seconds left on that timer. |
| `sensor.leave_by_timer_countdown` | Time left on that timer as text. |

Entity IDs depend on the name you gave the tracker.

The two ticking sensors update every few seconds (your choice) from stored data, so they never cost a Google request. If you use the Recorder, you may want to exclude them from history.

### Native apps and widgets

Some apps (for example Flux Dashboard) can only show an entity's **state**, not its attributes, and can't render custom Lovelace cards. Use `sensor.leave_by_countdown` (text) or `sensor.leave_by_seconds_remaining` (number) there.

### Timer-based cards

If your dashboard uses a card built around a `timer` helper, create a timer (and optionally an `input_text` helper) in **Settings → Devices & services → Helpers**, and select them in the **Countdown** step. Leave By starts, restarts and cancels the timer for you and writes the event name into the text helper. Leave By never touches helpers you don't select.

## Countdown timers

Leave By also runs ordinary countdown timers. When one ends, it does exactly what a leave alert does: flashes your lights, announces on your speakers and sends phone notifications. Timers need no Google key and cost nothing.

Start one by **typing it** into the **Quick timer** text box, or with the `leave_by.start_timer` action:

| Type | Means |
| --- | --- |
| `15` or `15 minutes` | 15 minutes from now |
| `1h30`, `1 hour 30 minutes` or `1:30` | 1 hour 30 minutes |
| `90s` | 90 seconds |
| `until 11:00`, `at 6:30 am` or `11pm` | the next time the clock shows that |
| `Laundry: 45 min` | the same, with a name before the colon |

With no am/pm, `until 11:00` means whichever 11:00 comes first, so at 10 pm it means tonight. A time that has already passed today means tomorrow.

You can run several timers at once, each with its own name. `sensor.leave_by_next_timer` shows the one that ends soonest and lists all of them in its `timers` attribute, and `sensor.leave_by_timer_seconds_remaining` and `sensor.leave_by_timer_countdown` count it down, the same way the leave countdown works. Timers survive restarts. One that ended while Home Assistant was off is announced if it was within the last 15 minutes, otherwise dropped quietly.

Actions: `start_timer` (a `duration` or an `until` time, plus an optional `label`), `pause_timer`, `resume_timer` and `cancel_timer`. With no `label`, they act on the timer that ends soonest. `cancel_timer` with `all: true` clears everything.

The spoken and notification text is the **Timer-finished message** setting (default "{label} timer is done."), which can use `{label}`, `{minutes}` and `{duration}`. A `leave_by_timer_finished` event with `label`, `message` and `duration_seconds` is also fired.

### Sharing a timer

You can give a friend a private link that shows one of your timers as a live countdown. They open it in any browser, with no login and no app.

Run `leave_by.share_timer` (with a `label` if more than one timer is running). It returns the link and also posts it as a notification in Home Assistant, ready to copy. The page shows only the timer's name and the time left, plus Paused, Done or Stopped when that applies. It never shows an address, an event, a calendar or anything else from your Home Assistant.

Sharing needs Home Assistant to be reachable from outside, through an external URL or Home Assistant Cloud. Without one, the action says so and creates nothing. Anyone who has the link can watch the timer, so send it only to people you want to see it.

The link works while the timer runs and for 10 minutes after it ends, then stops. `leave_by.stop_sharing` turns a link off at any time (`all: true` turns off every link).

## Services and events

| Service | Purpose |
|---|---|
| `leave_by.refresh` | Re-read calendars and travel times. |
| `leave_by.test_alert` | Simulate `heads_up`, `leave_now` or `late` using a made-up event. |
| `leave_by.dismiss_event` | Skip the current event. |

All three take an optional `config_entry_id` (default: every tracker).

Each alert also fires a `leave_by_alert` event on the bus, so you can add your own actions:

```yaml
automation:
  - alias: "Leave By: turn the porch light on"
    triggers:
      - trigger: event
        event_type: leave_by_alert
        event_data:
          tier: leave_now
    actions:
      - action: light.turn_on
        target:
          entity_id: light.porch
```

Event data: `tier`, `message`, `event`, `location`, `minutes`, `minutes_late`, `travel_minutes`, `leave_time`, `start_time`, `transit`, `leave_by`, `event_start`, `calendar`.

Events saved in any time zone (for example an invite written in GMT/UTC) are counted from the right moment, and every time Leave By shows (`leave_by`, `event_start` and the `upcoming` list) is in your Home Assistant time zone.

## Messages

Spoken and notification messages can use `{event}`, `{minutes}`, `{travel_minutes}`, `{minutes_late}`, `{location}`, `{leave_time}`, `{start_time}` and `{transit}`.

`{transit}` is a short hint for transit trips such as "Take Blue Line toward Doraville from Five Points at 6:42 PM", and is empty for other travel modes. The same text is in the `transit` attribute of the **Next event** sensor. Example: `Leave now for {event}. {transit}`

## Cost

Routes API requests are free up to a monthly allowance, then billed per 1,000 requests. At the time of writing Google gives 10,000 free requests a month for basic routes and 5,000 for the Pro tier, which includes driving with live traffic. Walking, cycling and transit are normally billed at the basic tier. Check [Google's pricing](https://developers.google.com/maps/billing-and-pricing/pricing) for current numbers.

Leave By asks Google for each located event every few minutes while it is inside your look-ahead window, then reuses the answer. That works out to about 27 requests per event. Roughly, 10,000 free requests covers about 12 events a day, and 5,000 covers about 6 a day of live-traffic driving. Turning off live traffic, or shortening the look-ahead window, lowers the count. To be safe, set a daily quota cap on the Routes API in Google Cloud and a budget alert.

## Good to know

- **Lights** are flashed with Home Assistant's `light.turn_on` `flash` option and return to their previous state (including off). Lights that don't support flashing may simply turn on. Color only applies to color-capable bulbs.
- **Speaker volume** is set before an announcement if you choose a volume, but is not restored afterwards. Leave it at 0 to keep each speaker's own volume.
- **Missed alerts.** If Home Assistant was offline when an alert was due, it is skipped rather than announced more than 15 minutes late.
- **Privacy.** Event locations, your origin, and your API key are sent to Google's Routes API to compute travel times. Nothing else leaves your system. Diagnostics downloads redact the key, addresses and event names.

## Troubleshooting

| Symptom | Fix |
|---|---|
| "The Routes API isn't enabled" | Enable it (setup step 3) and wait a minute. |
| "Google refused the request" | Usually billing isn't set up, or the key's restrictions are wrong. Allow **Routes API** and set Application restrictions to **None**. |
| An event isn't counted | It needs a time (not all-day), a real address (not a video link), and to be inside the look-ahead window. Check `skipped_events` on the Next event sensor. |
| Alert didn't fire | Check the alert isn't set to 0 minutes, and try **Send test alert**. Alerts older than 15 minutes when first seen are skipped. |
| Re-authentication prompt | Google rejected the key. Enter a new one when prompted. |

Enable debug logging:

```yaml
logger:
  logs:
    custom_components.leave_by: debug
```

## Development

```bash
pip install -r requirements_test.txt
pytest
```

## Support

Leave By is free and built in my spare time. If it gets you out the door on time, you can [buy me a coffee][bmc-url]. It keeps the project going.

[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-support-FFDD00?logo=buymeacoffee&logoColor=black)][bmc-url]

## License

MIT

[hacs-badge]: https://img.shields.io/badge/HACS-Custom-orange.svg
[hacs-url]: https://hacs.xyz
[ci-badge]: https://github.com/samclapp170/ha-leave-by/actions/workflows/validate.yml/badge.svg
[ci-url]: https://github.com/samclapp170/ha-leave-by/actions/workflows/validate.yml
[bmc-badge]: https://img.shields.io/badge/Buy%20Me%20a%20Coffee-support-FFDD00?logo=buymeacoffee&logoColor=black
[bmc-url]: https://www.buymeacoffee.com/samclapp
