# Changelog

## 0.4.0

- **Arrive early.** New "Arrive early by" setting in the Trip step, next to the time it takes to get to your car. Your leave time and all three alerts (Heads-up, Leave now, Running late) move earlier by that many minutes, so you can keep "getting to the car" and "a safety cushion" as two separate numbers. It is 0 by default, so existing setups behave exactly as before. The Next event sensor shows it as an `arrive_early_minutes` attribute.

## 0.3.0

- **Share a timer with a friend.** `leave_by.share_timer` makes a private link that shows one timer as a live countdown in any browser, with no login. `leave_by.stop_sharing` turns it off. The page shows only the timer's name and time left, and the link stops working 10 minutes after the timer ends. Needs Home Assistant to be reachable from outside.
- **New Leave By icon** in the brand's night blue and amber.
- **Alert names** now read Heads-up, Leave now and Running late everywhere in the setup screens.
- **New default wording** for the three spoken messages: the action comes first, and the Running late message states how far past your leave time you are instead of scolding. The default light colors now follow the brand's alert colors (amber, orange, berry). Existing setups keep the colors and messages they already saved; to adopt the new ones, change them under **Configure**.

## 0.2.0

- **Countdown timers** that use your lights, speakers and notifications. Start one by typing it into the new Quick timer box ("15 minutes", "until 11:00", "Laundry: 45 min") or with the `start_timer` action. Several named timers can run at once.
- New actions `start_timer`, `pause_timer`, `resume_timer`, `cancel_timer`; new sensors Next timer, Timer seconds remaining, Timer countdown; a `leave_by_timer_finished` event.
- New "Timer-finished message" setting.
- Timers persist across restarts.

## 0.1.1

- **Undo skip**: new "Undo skip" button and `leave_by.restore_events` action bring back skipped events. A `dismissed_events` attribute shows what is skipped.
- **Ignored events**: events dropped for having no location, or only a video-call link, are listed with the reason in the `ignored_events` attribute of the Next event sensor.
- **Transit summary**: transit trips now say which line to catch, toward where, from which stop and when. Available as the `{transit}` message placeholder, a `transit` attribute and a `leave_by_alert` event field.
- Cost guidance added to the README.
- GitHub Actions updated to versions that no longer use Node 20.

## 0.1.0

First release.

- Guided setup interview (API key walkthrough, calendars, trip, countdown, alerts, lights, speakers, notifications) and an options menu to change any answer later.
- Calendar-driven leave-by countdown using the Google Routes API: driving with live traffic, walking, cycling, timetable-aware transit.
- Per-event travel mode via `#transit`, `#drive`, `#walk`, `#bike` tags.
- Configurable time to get to the car.
- Heads-up, leave-now and running-late alerts: light flash with per-alert colors, text-to-speech, phone notifications, and a `leave_by_alert` event.
- Alerts fire on exact time, once per event, and survive restarts.
- Sensors, a binary sensor, buttons, services, diagnostics and reauthentication.
