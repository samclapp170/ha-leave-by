"""Pure helper logic for Leave By (no Home Assistant imports, easy to test)."""

from __future__ import annotations

import math
import re
from datetime import datetime, timedelta
from typing import Any

from .const import (
    ALERT_GRACE_SECONDS,
    MODE_TAGS,
    STYLE_CLOCK,
    TIER_HEADS_UP,
    TIER_LATE,
    TIER_LEAVE_NOW,
)

_VIRTUAL_PATTERN = re.compile(
    r"^(https?://|www\.)|zoom\.us|meet\.google\.com|teams\.microsoft\.com|"
    r"webex\.com|gotomeeting\.com|whereby\.com",
    re.IGNORECASE,
)


def is_virtual_location(location: str | None) -> bool:
    """Return True if the location is empty or just a video-call link."""
    if not location or not location.strip():
        return True
    return bool(_VIRTUAL_PATTERN.search(location.strip()))


def compute_leave_by(
    start: datetime, travel_seconds: float, buffer_minutes: float
) -> datetime:
    """Moment to start heading out: event start - travel time - buffer."""
    return start - timedelta(seconds=travel_seconds) - timedelta(minutes=buffer_minutes)


def seconds_until(target: datetime, now: datetime) -> int:
    """Whole seconds from now until target (negative once passed)."""
    return math.floor((target - now).total_seconds())


def format_countdown(seconds: int | None, style: str = STYLE_CLOCK) -> str | None:
    """Format a number of seconds as text.

    clock:    "1:05:09", "42:10", "-03:12" (negative = running late)
    friendly: "1h 05m", "42m", "45s", "Late 3m"
    """
    if seconds is None:
        return None
    late = seconds < 0
    total = abs(int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if style == STYLE_CLOCK:
        text = f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"
        return f"-{text}" if late else text
    if hours:
        text = f"{hours}h {minutes:02d}m"
    elif minutes:
        text = f"{minutes}m"
    else:
        text = f"{secs}s"
    return f"Late {text}" if late else text


def tier_time(
    leave_by: datetime, tier: str, heads_up_minutes: int, late_minutes: int
) -> datetime | None:
    """When a tier is due for an event, or None if that tier is disabled."""
    if tier == TIER_HEADS_UP:
        if heads_up_minutes <= 0:
            return None
        return leave_by - timedelta(minutes=heads_up_minutes)
    if tier == TIER_LEAVE_NOW:
        return leave_by
    if tier == TIER_LATE:
        if late_minutes <= 0:
            return None
        return leave_by + timedelta(minutes=late_minutes)
    return None


def classify_alert(
    now: datetime,
    due: datetime,
    event_start: datetime,
    grace_seconds: int = ALERT_GRACE_SECONDS,
) -> str:
    """Decide what to do with a tier: "wait", "fire" or "skip".

    * wait - not due yet
    * fire - due, within the grace window, and the event hasn't started
    * skip - due but too stale (e.g. Home Assistant was down) or event started
    """
    if now < due:
        return "wait"
    if now >= event_start:
        return "skip"
    if (now - due).total_seconds() > grace_seconds:
        return "skip"
    return "fire"


class _SafeDict(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def render_message(template: str, values: dict[str, Any]) -> str:
    """Fill {placeholders} in a message; unknown placeholders are left as-is."""
    try:
        return template.format_map(_SafeDict(values))
    except (ValueError, IndexError, KeyError):
        return template


def event_key(calendar: str, uid: str | None, summary: str, start: datetime) -> str:
    """Stable key identifying one occurrence of a calendar event."""
    return f"{calendar}|{uid or summary}|{start.isoformat()}"


def round_minutes(seconds: float) -> int:
    """Minutes rounded to the nearest whole minute (never negative)."""
    return max(0, int(round(seconds / 60)))


# "#transit" style tags. The lookbehind avoids HTML entities such as "&#39;".
_TAG_PATTERN = re.compile(r"(?<![\w&])#([A-Za-z]+)")


def parse_mode_tag(*texts: str | None) -> str | None:
    """Return the travel mode requested by a #tag in the given texts, if any.

    The first recognised tag wins, searching the texts in the order given.
    """
    for text in texts:
        if not text:
            continue
        for match in _TAG_PATTERN.finditer(text):
            mode = MODE_TAGS.get(match.group(1).lower())
            if mode:
                return mode
    return None


def format_boarding(line: str, stop: str, headsign: str, boards_at: str = "") -> str:
    """One-line transit hint, e.g. "Take Blue Line toward Doraville from Five Points at 6:42 PM"."""
    if not (line or stop):
        return ""
    text = f"Take {line}" if line else "Board"
    if headsign:
        text += f" toward {headsign}"
    if stop:
        text += f" from {stop}"
    if boards_at:
        text += f" at {boards_at}"
    return text


# --------------------------------------------------------------------- timers
_UNIT_SECONDS = {
    "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600,
    "m": 60, "min": 60, "mins": 60, "minute": 60, "minutes": 60,
    "s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1,
}  # fmt: skip
_CLOCK_PATTERN = re.compile(r"^(\d{1,2})(?::(\d{2}))?\s*(am|pm|a|p)?$")
_HMS_PATTERN = re.compile(r"^(\d+):(\d{2})(?::(\d{2}))?$")
_LABEL_PATTERN = re.compile(r"^([^:\d]*[A-Za-z][^:]*?)\s*:\s+(\S.*)$")
_UNTIL_PATTERN = re.compile(r"^(?:until|till|at|by)\s+(.+)$")
_PART_PATTERN = re.compile(r"(\d+(?:\.\d+)?)\s*([a-z]*)")


class TimerRequest:
    """What the user typed: a label plus either a length or an end time."""

    def __init__(
        self, label: str, seconds: int | None = None, until: datetime | None = None
    ) -> None:
        self.label = label
        self.seconds = seconds
        self.until = until

    def end(self, now: datetime) -> datetime:
        if self.until is not None:
            return self.until
        assert self.seconds is not None
        return now + timedelta(seconds=self.seconds)


def next_clock_time(hour: int, minute: int, now: datetime, meridiem: str | None) -> datetime:
    """Next moment the wall clock shows hour:minute (in now's timezone).

    With no am/pm and an hour of 12 or less, the sooner of the am and pm
    readings wins, so "until 11:00" at 10 pm means tonight.
    """
    if meridiem:
        pm = meridiem.startswith("p")
        hours = [(hour % 12) + (12 if pm else 0)]
    elif hour <= 12:
        hours = sorted({hour % 24, (hour + 12) % 24})
    else:
        hours = [hour]
    candidates = []
    for h in hours:
        if not 0 <= h < 24 or not 0 <= minute < 60:
            raise ValueError(f"'{hour}:{minute:02d}' is not a valid time")
        moment = now.replace(hour=h, minute=minute, second=0, microsecond=0)
        if moment <= now:
            moment += timedelta(days=1)
        candidates.append(moment)
    return min(candidates)


def parse_duration(text: str) -> int:
    """Seconds from "15", "15 min", "1h30", "1 hour 30 minutes", "1:30", "0:45:00"."""
    body = text.strip().lower().replace(",", " ").replace(" and ", " ")
    hms = _HMS_PATTERN.match(body)
    if hms:
        a, b, c = int(hms[1]), int(hms[2]), hms[3]
        total = a * 3600 + b * 60 + int(c) if c is not None else a * 3600 + b * 60
    else:
        leftover = _PART_PATTERN.sub("", body).strip()
        parts = _PART_PATTERN.findall(body)
        if not parts or leftover:
            raise ValueError(f"Could not read '{text}' as a time")
        total = 0.0
        for number, unit in parts:
            if unit and unit not in _UNIT_SECONDS:
                raise ValueError(f"Unknown time unit '{unit}'")
            total += float(number) * _UNIT_SECONDS.get(unit or "m", 60)
        total = int(round(total))
    if total <= 0:
        raise ValueError("A timer needs to be longer than zero")
    return int(total)


def parse_timer_input(text: str, now: datetime, default_label: str = "Timer") -> TimerRequest:
    """Understand "15 minutes", "until 11:00", "11pm", or "Laundry: 45 min"."""
    raw = (text or "").strip()
    if not raw:
        raise ValueError("Type a length like '15 minutes' or a time like 'until 11:00'")
    label = default_label
    match = _LABEL_PATTERN.match(raw)
    if match and match[1].strip().lower() not in {"until", "till", "at", "by"}:
        label, raw = match[1].strip(), match[2].strip()
    body = raw.lower()

    until = _UNTIL_PATTERN.match(body)
    clock_text = until[1] if until else None
    if clock_text is None and re.search(r"\d\s*(am|pm)$", body):
        clock_text = body
    if clock_text is not None:
        clock = _CLOCK_PATTERN.match(clock_text.strip())
        if not clock:
            raise ValueError(f"Could not read '{raw}' as a time of day")
        end = next_clock_time(int(clock[1]), int(clock[2] or 0), now, clock[3])
        return TimerRequest(label, until=end)
    return TimerRequest(label, seconds=parse_duration(body))


def format_duration(seconds: int) -> str:
    """"15 minutes", "1 hour 30 minutes", "45 seconds"."""
    seconds = max(0, int(seconds))
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    parts = []
    if hours:
        parts.append(f"{hours} hour{'s' if hours != 1 else ''}")
    if minutes:
        parts.append(f"{minutes} minute{'s' if minutes != 1 else ''}")
    if secs and not hours:
        parts.append(f"{secs} second{'s' if secs != 1 else ''}")
    return " ".join(parts) or "0 seconds"
