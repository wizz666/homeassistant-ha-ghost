"""HA Ghost sensors — status and pattern statistics."""
from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import HaGhostCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: HaGhostCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([
        HaGhostStatusSensor(coordinator, entry),
        HaGhostPatternsSensor(coordinator, entry),
    ])


class _GhostSensorBase(SensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, coordinator: HaGhostCoordinator, entry: ConfigEntry) -> None:
        self._coordinator = coordinator
        self._entry = entry

    async def async_added_to_hass(self) -> None:
        self._coordinator.async_add_listener(self.async_write_ha_state)

    @property
    def device_info(self) -> dict:
        return {
            "identifiers": {(DOMAIN, self._entry.entry_id)},
            "name": "HA Ghost",
            "manufacturer": "HA Ghost",
            "model": "Behavioral Pattern Simulator",
            "entry_type": "service",
        }


class HaGhostStatusSensor(_GhostSensorBase):
    """Reports current ghost status: learning / ready / active."""

    _attr_icon = "mdi:ghost"

    def __init__(self, coordinator: HaGhostCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_status"
        self._attr_name = "Status"

    @property
    def native_value(self) -> str:
        if self._coordinator.player.is_active:
            return "active"
        if not self._coordinator.has_sufficient_data:
            return "learning"
        return "ready"

    @property
    def extra_state_attributes(self) -> dict:
        return {
            "days_recorded": self._coordinator.days_recorded,
            "days_required": self._coordinator.min_days,
            "patterns_today": self._coordinator.patterns_count,
            "next_event": self._coordinator.next_event,
            "ghost_active": self._coordinator.player.is_active,
            "tracked_domains": self._coordinator.tracked_domains,
        }


class HaGhostPatternsSensor(_GhostSensorBase):
    """Reports how many consistent patterns have been learned for today."""

    _attr_icon = "mdi:chart-timeline-variant"
    _attr_native_unit_of_measurement = "patterns"

    def __init__(self, coordinator: HaGhostCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_patterns"
        self._attr_name = "Patterns"

    @property
    def native_value(self) -> int:
        return self._coordinator.patterns_count

    @property
    def extra_state_attributes(self) -> dict:
        day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        weeks_per_day = {
            day_names[int(wd)]: len(dates)
            for wd, dates in self._coordinator._seen_dates.items()
            if int(wd) < 7
        }
        return {
            "total_events_stored": len(self._coordinator._events),
            "days_recorded": self._coordinator.days_recorded,
            "observations_per_weekday": weeks_per_day,
            "consistency_threshold": self._coordinator.consistency_threshold,
        }
