"""Config flow for HA Ghost."""
from __future__ import annotations

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_AWAY_ENTITY,
    CONF_CONSISTENCY_THRESHOLD,
    CONF_JITTER_MINUTES,
    CONF_MIN_DAYS,
    CONF_PERSON_ENTITIES,
    CONF_TRACKED_DOMAINS,
    DEFAULT_CONSISTENCY_THRESHOLD,
    DEFAULT_JITTER_MINUTES,
    DEFAULT_MIN_DAYS,
    DEFAULT_TRACKED_DOMAINS,
    DOMAIN,
    SELECTABLE_DOMAINS,
)


class HaGhostConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")

        if user_input is not None:
            # Clean empty away entity
            if not user_input.get(CONF_AWAY_ENTITY):
                user_input.pop(CONF_AWAY_ENTITY, None)
            return self.async_create_entry(title="HA Ghost", data=user_input)

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Required(CONF_TRACKED_DOMAINS, default=DEFAULT_TRACKED_DOMAINS):
                    selector.selector({
                        "select": {
                            "options": SELECTABLE_DOMAINS,
                            "multiple": True,
                            "mode": "list",
                        }
                    }),
                vol.Optional(CONF_PERSON_ENTITIES, default=[]):
                    selector.selector({
                        "entity": {
                            "domain": "person",
                            "multiple": True,
                        }
                    }),
                vol.Optional(CONF_AWAY_ENTITY):
                    selector.selector({
                        "entity": {
                            "domain": ["input_boolean", "binary_sensor"],
                        }
                    }),
            }),
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return HaGhostOptionsFlow(config_entry)


class HaGhostOptionsFlow(config_entries.OptionsFlow):
    def __init__(self, entry) -> None:
        self._entry = entry

    async def async_step_init(self, user_input=None):
        if user_input is not None:
            if not user_input.get(CONF_AWAY_ENTITY):
                user_input.pop(CONF_AWAY_ENTITY, None)
            return self.async_create_entry(title="", data=user_input)

        cur = self._entry.options or self._entry.data

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({
                vol.Required(
                    CONF_TRACKED_DOMAINS,
                    default=cur.get(CONF_TRACKED_DOMAINS, DEFAULT_TRACKED_DOMAINS),
                ):
                    selector.selector({
                        "select": {
                            "options": SELECTABLE_DOMAINS,
                            "multiple": True,
                            "mode": "list",
                        }
                    }),
                vol.Optional(
                    CONF_PERSON_ENTITIES,
                    default=cur.get(CONF_PERSON_ENTITIES, []),
                ):
                    selector.selector({
                        "entity": {
                            "domain": "person",
                            "multiple": True,
                        }
                    }),
                vol.Optional(
                    CONF_AWAY_ENTITY,
                    default=cur.get(CONF_AWAY_ENTITY, ""),
                ):
                    selector.selector({
                        "entity": {
                            "domain": ["input_boolean", "binary_sensor"],
                        }
                    }),
                vol.Optional(
                    CONF_MIN_DAYS,
                    default=int(cur.get(CONF_MIN_DAYS, DEFAULT_MIN_DAYS)),
                ):
                    selector.selector({
                        "number": {"min": 3, "max": 30, "step": 1, "mode": "slider"}
                    }),
                vol.Optional(
                    CONF_JITTER_MINUTES,
                    default=int(cur.get(CONF_JITTER_MINUTES, DEFAULT_JITTER_MINUTES)),
                ):
                    selector.selector({
                        "number": {"min": 0, "max": 60, "step": 5, "mode": "slider"}
                    }),
                vol.Optional(
                    CONF_CONSISTENCY_THRESHOLD,
                    default=float(cur.get(CONF_CONSISTENCY_THRESHOLD, DEFAULT_CONSISTENCY_THRESHOLD)),
                ):
                    selector.selector({
                        "number": {"min": 0.1, "max": 1.0, "step": 0.05, "mode": "slider"}
                    }),
            }),
        )
