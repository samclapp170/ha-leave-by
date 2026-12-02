# Changelog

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
