"""Countdown timers that run the same lights, speakers and notifications."""

from __future__ import annotations

import logging
import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.core import CALLBACK_TYPE, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util import ulid as ulid_util

from .alerts import async_dispatch_timer
from .const import ALERT_GRACE_SECONDS, DEFAULT_TIMER_LABEL, DOMAIN
from .share import STATE_DONE, STATE_STOPPED, ShareManager

if TYPE_CHECKING:
    from .coordinator import LeaveByCoordinator

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
MAX_TIMERS = 20


@dataclass
class TimerItem:
    """One countdown timer, running (has an end) or paused (has time left)."""

    id: str
    label: str
    end: datetime
    duration: int  # the originally requested length, in seconds
    paused_remaining: int | None = None

    @property
    def running(self) -> bool:
        return self.paused_remaining is None

    def remaining(self, now: datetime) -> int:
        if self.paused_remaining is not None:
            return self.paused_remaining
        return max(0, math.ceil((self.end - now).total_seconds()))

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "end": self.end.isoformat(),
            "duration": self.duration,
            "paused_remaining": self.paused_remaining,
        }


class TimerManager:
    """Owns every timer for one Leave By tracker."""

    def __init__(self, coordinator: LeaveByCoordinator) -> None:
        self._coordinator = coordinator
        self._hass = coordinator.hass
        entry_id = coordinator.config_entry.entry_id
        self._store: Store[dict[str, Any]] = Store(
            self._hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}.timers"
        )
        self.timers: dict[str, TimerItem] = {}
        self._wakes: dict[str, CALLBACK_TYPE] = {}
        self._listeners: list[Callable[[], None]] = []
        self.shares = ShareManager(self)

    # ------------------------------------------------------------- listeners
    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> CALLBACK_TYPE:
        """Call listener whenever the set of timers changes."""
        self._listeners.append(listener)

        @callback
        def remove() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return remove

    @callback
    def _notify(self) -> None:
        for listener in list(self._listeners):
            listener()

    # ---------------------------------------------------------------- queries
    def sorted_running(self) -> list[TimerItem]:
        return sorted((t for t in self.timers.values() if t.running), key=lambda t: t.end)

    def soonest(self) -> TimerItem | None:
        running = self.sorted_running()
        return running[0] if running else None

    def snapshot(self, now: datetime) -> list[dict[str, Any]]:
        """Timers for display: running ones soonest first, then paused ones."""
        paused = [t for t in self.timers.values() if not t.running]
        return [
            {
                "label": t.label,
                "remaining_seconds": t.remaining(now),
                "ends_at": t.end.isoformat() if t.running else None,
                "paused": not t.running,
            }
            for t in [*self.sorted_running(), *paused]
        ]

    def find(self, label: str | None) -> TimerItem:
        """A timer by label (running or paused), or the soonest if no label given."""
        return self._find(label, running=None)

    def _find(self, label: str | None, *, running: bool | None) -> TimerItem:
        """Timer by label (case-insensitive), or the soonest if no label given."""
        pool = [
            t
            for t in self.timers.values()
            if running is None or t.running == running
        ]
        if label:
            pool = [t for t in pool if t.label.casefold() == label.strip().casefold()]
        if not pool:
            what = f"called '{label}'" if label else "to act on"
            raise ServiceValidationError(f"No matching timer {what}")
        return min(pool, key=lambda t: t.end if t.running else dt_util.utcnow() + timedelta(days=9999))

    # ------------------------------------------------------------ persistence
    async def async_load(self) -> None:
        stored = await self._store.async_load() or {}
        now = dt_util.utcnow()
        finished: list[TimerItem] = []
        for raw in stored.get("timers", []):
            try:
                item = TimerItem(
                    id=raw["id"],
                    label=raw["label"],
                    end=dt_util.parse_datetime(raw["end"]) or now,
                    duration=int(raw["duration"]),
                    paused_remaining=raw.get("paused_remaining"),
                )
            except (KeyError, TypeError, ValueError):
                continue
            if item.running and item.end <= now:
                # Ended while Home Assistant was down: announce only if recent.
                if (now - item.end).total_seconds() <= ALERT_GRACE_SECONDS:
                    finished.append(item)
                continue
            self.timers[item.id] = item
            if item.running:
                self._schedule(item)
        if finished or len(self.timers) != len(stored.get("timers", [])):
            await self._async_save()
        await self.shares.async_load()
        for item in finished:
            self._hass.async_create_task(
                async_dispatch_timer(self._hass, self._coordinator.cfg, item.label, item.duration),
                name="leave_by timer finished",
            )

    async def _async_save(self) -> None:
        await self._store.async_save({"timers": [t.as_dict() for t in self.timers.values()]})

    # --------------------------------------------------------------- scheduling
    @callback
    def _schedule(self, item: TimerItem) -> None:
        self._unschedule(item.id)

        async def _fire(_now: datetime) -> None:
            self._wakes.pop(item.id, None)
            await self._async_finish(item.id)

        self._wakes[item.id] = async_track_point_in_utc_time(self._hass, _fire, item.end)

    @callback
    def _unschedule(self, timer_id: str) -> None:
        unsub = self._wakes.pop(timer_id, None)
        if unsub:
            unsub()

    @callback
    def async_shutdown(self) -> None:
        for unsub in self._wakes.values():
            unsub()
        self._wakes.clear()

    async def _async_finish(self, timer_id: str) -> None:
        item = self.timers.get(timer_id)
        if item is None or not item.running:
            return
        del self.timers[timer_id]
        await self._async_save()
        await self.shares.async_ended(timer_id, STATE_DONE)
        self._notify()
        await async_dispatch_timer(
            self._hass, self._coordinator.cfg, item.label, item.duration
        )

    # ------------------------------------------------------------ operations
    async def async_start(
        self,
        label: str | None = None,
        *,
        seconds: int | None = None,
        until: datetime | None = None,
    ) -> TimerItem:
        """Start a timer for a length, or until a moment."""
        if (seconds is None) == (until is None):
            raise ServiceValidationError("Give either a length or a time, not both")
        if len(self.timers) >= MAX_TIMERS:
            raise ServiceValidationError(f"At most {MAX_TIMERS} timers at once")
        now = dt_util.utcnow()
        end = now + timedelta(seconds=seconds) if seconds is not None else dt_util.as_utc(until)
        duration = max(1, math.ceil((end - now).total_seconds()))
        if duration <= 0:
            raise ServiceValidationError("That time has already passed")
        item = TimerItem(
            id=ulid_util.ulid_now(),
            label=(label or "").strip() or DEFAULT_TIMER_LABEL,
            end=end,
            duration=duration,
        )
        self.timers[item.id] = item
        self._schedule(item)
        await self._async_save()
        self._notify()
        return item

    async def async_pause(self, label: str | None = None) -> TimerItem:
        item = self._find(label, running=True)
        item.paused_remaining = item.remaining(dt_util.utcnow())
        self._unschedule(item.id)
        await self._async_save()
        self._notify()
        return item

    async def async_resume(self, label: str | None = None) -> TimerItem:
        item = self._find(label, running=False)
        item.end = dt_util.utcnow() + timedelta(seconds=item.paused_remaining or 0)
        item.paused_remaining = None
        self._schedule(item)
        await self._async_save()
        self._notify()
        return item

    async def async_cancel(self, label: str | None = None, *, everything: bool = False) -> int:
        """Cancel one timer (by label, else the soonest) or all of them."""
        if everything:
            count = len(self.timers)
            for timer_id in list(self.timers):
                self._unschedule(timer_id)
                await self.shares.async_ended(timer_id, STATE_STOPPED)
            self.timers.clear()
        else:
            item = self._find(label, running=None)
            self._unschedule(item.id)
            del self.timers[item.id]
            await self.shares.async_ended(item.id, STATE_STOPPED)
            count = 1
        await self._async_save()
        self._notify()
        return count
