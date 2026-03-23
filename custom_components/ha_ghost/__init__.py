"""HA Ghost — learns your home's behavior and simulates it when you're away."""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall

from .const import DOMAIN
from .coordinator import HaGhostCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS = ["sensor"]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    hass.data.setdefault(DOMAIN, {})

    coordinator = HaGhostCoordinator(hass, entry)
    await coordinator.async_start()
    hass.data[DOMAIN][entry.entry_id] = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(async_reload_entry))

    # Welcome notification on fresh install
    if coordinator.days_recorded == 0:
        await hass.services.async_call(
            "persistent_notification",
            "create",
            {
                "title": "HA Ghost installed!",
                "message": (
                    "HA Ghost is now silently watching and learning your home's behavior.\n\n"
                    "**How it works:**\n"
                    "Ghost records when you turn lights on/off, use switches, and control "
                    "media players. After collecting patterns for a few days, it can simulate "
                    "your presence when you're away — making your home look occupied.\n\n"
                    f"**Status:** Learning (needs {coordinator.min_days} days of data)\n\n"
                    "**Services available:**\n"
                    "• `ha_ghost.preview` — see what ghost will simulate today\n"
                    "• `ha_ghost.activate` — manually start ghost mode\n"
                    "• `ha_ghost.deactivate` — stop ghost mode\n"
                    "• `ha_ghost.clear_patterns` — reset all learned data"
                ),
                "notification_id": "ha_ghost_welcome",
            },
        )

    # ── Services ──────────────────────────────────────────────────────────

    async def handle_activate(call: ServiceCall) -> None:
        await coordinator.async_activate()

    async def handle_deactivate(call: ServiceCall) -> None:
        await coordinator.async_deactivate()

    async def handle_clear_patterns(call: ServiceCall) -> None:
        await coordinator.async_clear_patterns()

    async def handle_preview(call: ServiceCall) -> None:
        await coordinator.async_preview()

    hass.services.async_register(DOMAIN, "activate", handle_activate)
    hass.services.async_register(DOMAIN, "deactivate", handle_deactivate)
    hass.services.async_register(DOMAIN, "clear_patterns", handle_clear_patterns)
    hass.services.async_register(DOMAIN, "preview", handle_preview)

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    coordinator: HaGhostCoordinator = hass.data[DOMAIN][entry.entry_id]
    await coordinator.async_stop()

    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id)
        for service in ("activate", "deactivate", "clear_patterns", "preview"):
            hass.services.async_remove(DOMAIN, service)
    return unload_ok


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await async_unload_entry(hass, entry)
    await async_setup_entry(hass, entry)
