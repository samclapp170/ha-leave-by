"""Leave By: tells you when to leave, not just when the event starts."""

from __future__ import annotations

import logging

import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.components import persistent_notification
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util

from .share_view import ShareView
from .const import DOMAIN, PLATFORMS, TIER_LEAVE_NOW, TIERS
from .coordinator import LeaveByConfigEntry, LeaveByCoordinator
from .logic import next_clock_time

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

SERVICE_REFRESH = "refresh"
SERVICE_TEST_ALERT = "test_alert"
SERVICE_DISMISS_EVENT = "dismiss_event"
SERVICE_RESTORE_EVENTS = "restore_events"
SERVICE_START_TIMER = "start_timer"
SERVICE_PAUSE_TIMER = "pause_timer"
SERVICE_RESUME_TIMER = "resume_timer"
SERVICE_CANCEL_TIMER = "cancel_timer"
SERVICE_SHARE_TIMER = "share_timer"
SERVICE_STOP_SHARING = "stop_sharing"
ATTR_LABEL = "label"
ATTR_DURATION = "duration"
ATTR_UNTIL = "until"
ATTR_ALL = "all"
ATTR_ENTRY_ID = "config_entry_id"
ATTR_TIER = "tier"

_BASE_SCHEMA = vol.Schema({vol.Optional(ATTR_ENTRY_ID): cv.string})
_TEST_SCHEMA = _BASE_SCHEMA.extend(
    {vol.Optional(ATTR_TIER, default=TIER_LEAVE_NOW): vol.In(TIERS)}
)


_START_TIMER_SCHEMA = _BASE_SCHEMA.extend(
    {
        vol.Optional(ATTR_LABEL): cv.string,
        vol.Optional(ATTR_DURATION): cv.time_period,
        vol.Optional(ATTR_UNTIL): cv.time,
    }
)
_LABEL_SCHEMA = _BASE_SCHEMA.extend({vol.Optional(ATTR_LABEL): cv.string})
_CANCEL_SCHEMA = _LABEL_SCHEMA.extend({vol.Optional(ATTR_ALL, default=False): cv.boolean})


def _coordinators(hass: HomeAssistant, call: ServiceCall) -> list[LeaveByCoordinator]:
    """Coordinators a service call targets (all loaded entries unless one is named)."""
    entries = [
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if e.state is ConfigEntryState.LOADED
    ]
    wanted = call.data.get(ATTR_ENTRY_ID)
    if wanted:
        entries = [e for e in entries if e.entry_id == wanted]
        if not entries:
            raise ServiceValidationError(
                f"No loaded Leave By entry with id {wanted}"
            )
    if not entries:
        raise ServiceValidationError("Leave By is not set up")
    return [e.runtime_data for e in entries]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the integration's services and the share page."""
    hass.http.register_view(ShareView())

    async def _refresh(call: ServiceCall) -> None:
        for coordinator in _coordinators(hass, call):
            await coordinator.async_request_refresh()

    async def _test_alert(call: ServiceCall) -> None:
        for coordinator in _coordinators(hass, call):
            await coordinator.async_test_alert(call.data[ATTR_TIER])

    async def _dismiss(call: ServiceCall) -> None:
        for coordinator in _coordinators(hass, call):
            await coordinator.async_dismiss_current()

    async def _restore(call: ServiceCall) -> None:
        for coordinator in _coordinators(hass, call):
            await coordinator.async_restore_events()

    def _one(call: ServiceCall) -> LeaveByCoordinator:
        """The single tracker a timer belongs to (never start one twice)."""
        coordinators = _coordinators(hass, call)
        if len(coordinators) > 1:
            raise ServiceValidationError(
                "More than one Leave By tracker is set up; choose one with config_entry_id"
            )
        return coordinators[0]

    async def _start_timer(call: ServiceCall) -> None:
        duration = call.data.get(ATTR_DURATION)
        until = call.data.get(ATTR_UNTIL)
        if (duration is None) == (until is None):
            raise ServiceValidationError("Give either a duration or an until time")
        seconds = None
        end = None
        if duration is not None:
            seconds = int(duration.total_seconds())
            if seconds <= 0:
                raise ServiceValidationError("A timer needs to be longer than zero")
        else:
            # The time selector is 24-hour, so tell the helper which half of the day.
            end = next_clock_time(
                until.hour, until.minute, dt_util.now(), "am" if until.hour < 12 else "pm"
            )
            end = end.replace(second=until.second)
        await _one(call).timers.async_start(call.data.get(ATTR_LABEL), seconds=seconds, until=end)

    async def _pause_timer(call: ServiceCall) -> None:
        await _one(call).timers.async_pause(call.data.get(ATTR_LABEL))

    async def _resume_timer(call: ServiceCall) -> None:
        await _one(call).timers.async_resume(call.data.get(ATTR_LABEL))

    async def _cancel_timer(call: ServiceCall) -> None:
        await _one(call).timers.async_cancel(
            call.data.get(ATTR_LABEL), everything=call.data[ATTR_ALL]
        )

    hass.services.async_register(DOMAIN, SERVICE_START_TIMER, _start_timer, _START_TIMER_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_PAUSE_TIMER, _pause_timer, _LABEL_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_RESUME_TIMER, _resume_timer, _LABEL_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_CANCEL_TIMER, _cancel_timer, _CANCEL_SCHEMA)
    async def _share_timer(call: ServiceCall) -> ServiceResponse:
        timers = _one(call).timers
        label = call.data.get(ATTR_LABEL)
        if not label and len(timers.timers) > 1:
            raise ServiceValidationError(
                "Several timers are running; say which one to share by name"
            )
        item = timers.find(label)
        try:
            base = get_url(hass, allow_internal=False, prefer_external=True)
        except NoURLAvailableError as err:
            raise ServiceValidationError(
                "Sharing needs Home Assistant to be reachable from outside. "
                "Set an external URL (or use Home Assistant Cloud) first."
            ) from err
        share = await timers.shares.async_share(item)
        url = f"{base}/api/leave_by/share/{share.token}"
        persistent_notification.async_create(
            hass,
            f"Anyone with this link can watch the {item.label} timer:\n\n{url}\n\n"
            "Turn it off with the Stop sharing action.",
            title="Leave By timer link",
            notification_id=f"{DOMAIN}_share_{share.token[:8]}",
        )
        return {"url": url, "label": item.label}

    async def _stop_sharing(call: ServiceCall) -> None:
        await _one(call).timers.shares.async_revoke(
            call.data.get(ATTR_LABEL), everything=call.data[ATTR_ALL]
        )

    hass.services.async_register(
        DOMAIN,
        SERVICE_SHARE_TIMER,
        _share_timer,
        _LABEL_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(DOMAIN, SERVICE_STOP_SHARING, _stop_sharing, _CANCEL_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_REFRESH, _refresh, _BASE_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_TEST_ALERT, _test_alert, _TEST_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_DISMISS_EVENT, _dismiss, _BASE_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_RESTORE_EVENTS, _restore, _BASE_SCHEMA)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: LeaveByConfigEntry) -> bool:
    """Set up one Leave By tracker."""
    coordinator = LeaveByCoordinator(hass, entry)
    await coordinator.async_load()
    # Raises ConfigEntryAuthFailed (starting reauth) if the Google key is rejected.
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload_on_update))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: LeaveByConfigEntry) -> bool:
    """Unload a tracker and stop its scheduled wake-ups."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        entry.runtime_data.async_shutdown_listeners()
        entry.runtime_data.timers.async_shutdown()
    return unloaded


async def _async_reload_on_update(
    hass: HomeAssistant, entry: LeaveByConfigEntry
) -> None:
    """Apply changed options by reloading."""
    await hass.config_entries.async_reload(entry.entry_id)
