"""Private share links that let a friend watch one timer."""

from __future__ import annotations

import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN

if TYPE_CHECKING:
    from .timers import TimerItem, TimerManager

STORAGE_VERSION = 1
# How long a finished or stopped timer stays viewable before its link dies.
LINGER = timedelta(minutes=10)

STATE_RUNNING = "running"
STATE_PAUSED = "paused"
STATE_DONE = "done"
STATE_STOPPED = "stopped"


@dataclass
class Share:
    """A link to one timer. Running state is read live from the timer itself."""

    token: str
    timer_id: str
    label: str
    duration: int
    ended_at: datetime | None = None
    ended_state: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "token": self.token,
            "timer_id": self.timer_id,
            "label": self.label,
            "duration": self.duration,
            "ended_at": self.ended_at.isoformat() if self.ended_at else None,
            "ended_state": self.ended_state,
        }


class ShareManager:
    """Owns every share link for one Leave By tracker."""

    def __init__(self, timers: TimerManager) -> None:
        self._timers = timers
        self._hass = timers._hass
        entry_id = timers._coordinator.config_entry.entry_id
        self._store: Store[dict[str, Any]] = Store(
            self._hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}.shares"
        )
        self.shares: dict[str, Share] = {}

    # ------------------------------------------------------------ persistence
    async def async_load(self) -> None:
        stored = await self._store.async_load() or {}
        now = dt_util.utcnow()
        for raw in stored.get("shares", []):
            try:
                share = Share(
                    token=raw["token"],
                    timer_id=raw["timer_id"],
                    label=raw["label"],
                    duration=int(raw["duration"]),
                    ended_at=dt_util.parse_datetime(raw["ended_at"]) if raw.get("ended_at") else None,
                    ended_state=raw.get("ended_state"),
                )
            except (KeyError, TypeError, ValueError):
                continue
            if share.ended_at is None and share.timer_id not in self._timers.timers:
                # The timer ended while Home Assistant was down.
                share.ended_at, share.ended_state = now, STATE_DONE
            self.shares[share.token] = share
        self._purge(now)
        await self._async_save()

    async def _async_save(self) -> None:
        await self._store.async_save({"shares": [s.as_dict() for s in self.shares.values()]})

    def _purge(self, now: datetime) -> None:
        """Drop links whose timer ended more than LINGER ago."""
        expired = [
            token
            for token, share in self.shares.items()
            if share.ended_at is not None and now - share.ended_at > LINGER
        ]
        for token in expired:
            del self.shares[token]
        if expired:
            self._hass.async_create_task(self._async_save(), name="leave_by share purge")

    # ------------------------------------------------------------- operations
    async def async_share(self, item: TimerItem) -> Share:
        """The share link for a timer, made on first use."""
        for share in self.shares.values():
            if share.timer_id == item.id:
                return share
        share = Share(
            token=secrets.token_urlsafe(24),
            timer_id=item.id,
            label=item.label,
            duration=item.duration,
        )
        self.shares[share.token] = share
        await self._async_save()
        return share

    async def async_ended(self, timer_id: str, state: str) -> None:
        """A timer finished or was cancelled: keep its link for a short while."""
        now = dt_util.utcnow()
        changed = False
        for share in self.shares.values():
            if share.timer_id == timer_id and share.ended_at is None:
                share.ended_at, share.ended_state = now, state
                changed = True
        if changed:
            await self._async_save()

    async def async_revoke(self, label: str | None, *, everything: bool = False) -> int:
        """Turn off one link (by timer label) or all of them."""
        if everything:
            count = len(self.shares)
            self.shares.clear()
        else:
            if label:
                matches = [s for s in self.shares.values() if s.label.casefold() == label.strip().casefold()]
            else:
                matches = list(self.shares.values())
            if not matches:
                what = f"called '{label}'" if label else "to stop sharing"
                raise ServiceValidationError(f"No shared timer {what}")
            if len(matches) > 1:
                raise ServiceValidationError("More than one timer is shared; say which by label")
            del self.shares[matches[0].token]
            count = 1
        await self._async_save()
        return count

    # ---------------------------------------------------------------- queries
    def lookup(self, token: str) -> Share | None:
        """The live share for a token, comparing every token in constant time."""
        self._purge(dt_util.utcnow())
        found: Share | None = None
        candidate = token.encode()
        for share in self.shares.values():
            if hmac.compare_digest(candidate, share.token.encode()):
                found = share
        return found

    def payload(self, share: Share, now: datetime) -> dict[str, Any]:
        """What the friend's page may see: label, state and time left, nothing else."""
        timer = self._timers.timers.get(share.timer_id)
        if share.ended_at is not None or timer is None:
            state = share.ended_state or STATE_DONE
            remaining, ends_at = 0, None
        elif timer.running:
            state, remaining, ends_at = STATE_RUNNING, timer.remaining(now), timer.end.isoformat()
        else:
            state, remaining, ends_at = STATE_PAUSED, timer.remaining(now), None
        return {
            "label": share.label,
            "state": state,
            "remaining_seconds": remaining,
            "ends_at": ends_at,
            "server_time": now.isoformat(),
        }
