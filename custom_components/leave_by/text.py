"""A text box for starting a timer by typing it."""

from __future__ import annotations

from homeassistant.components.text import TextEntity, TextMode
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import LeaveByConfigEntry
from .entity import LeaveByEntity
from .logic import parse_timer_input

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LeaveByConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities([QuickTimerText(entry.runtime_data)])


class QuickTimerText(LeaveByEntity, TextEntity):
    """Type "15 minutes", "until 11:00" or "Laundry: 45 min" to start a timer."""

    _attr_mode = TextMode.TEXT
    _attr_native_max = 100
    _attr_native_value = ""

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "quick_timer")

    async def async_set_value(self, value: str) -> None:
        try:
            request = parse_timer_input(value, dt_util.now())
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
        await self.coordinator.timers.async_start(
            request.label, seconds=request.seconds, until=request.until
        )
