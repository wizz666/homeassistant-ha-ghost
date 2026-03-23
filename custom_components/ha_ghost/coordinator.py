"""HA Ghost coordinator — records behavioral patterns and orchestrates playback."""
from __future__ import annotations

import asyncio
import json
import logging
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_STATE_CHANGED, STATE_HOME, STATE_NOT_HOME
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event

from .const import (
    BUCKET_MINUTES,
    CONF_AWAY_ENTITY,
    CONF_CONSISTENCY_THRESHOLD,
    CONF_JITTER_MINUTES,
    CONF_MAX_WEEKS,
    CONF_MIN_DAYS,
    CONF_PERSON_ENTITIES,
    CONF_TRACKED_DOMAINS,
    DEFAULT_CONSISTENCY_THRESHOLD,
    DEFAULT_JITTER_MINUTES,
    DEFAULT_MAX_EVENTS,
    DEFAULT_MAX_WEEKS,
    DEFAULT_MIN_DAYS,
    DEFAULT_TRACKED_DOMAINS,
    SAFE_EXCLUDE_DOMAINS,
    STATUS_ACTIVE,
    STATUS_IDLE,
    STATUS_LEARNING,
)
from .player import GhostPlayer

_LOGGER = logging.getLogger(__name__)

# Expose for player
HaGhostCoordinator_BUCKET_MINUTES = BUCKET_MINUTES


class HaGhostCoordinator:
    """Owns all Ghost state: pattern storage, recording, presence detection, playback."""

    BUCKET_MINUTES = BUCKET_MINUTES

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.status: str = STATUS_IDLE

        # Pattern data
        self._events: list[dict] = []
        self._seen_dates: dict[str, list[str]] = {}  # {weekday_str: [date_str, ...]}

        # Listeners for sensor updates
        self._listeners: list = []

        # HA subscriptions
        self._state_unsub = None
        self._person_unsubs: list = []
        self._away_unsub = None

        self._patterns_file = Path(hass.config.path(".ha_ghost_patterns.json"))
        self.player = GhostPlayer(hass, self)

    # ── Listener pattern ──────────────────────────────────────────────────

    def async_add_listener(self, cb) -> None:
        self._listeners.append(cb)

    def _notify(self) -> None:
        for cb in self._listeners:
            cb()

    # ── Config helpers ────────────────────────────────────────────────────

    def _cfg(self, key: str, default):
        return self.entry.options.get(key, self.entry.data.get(key, default))

    @property
    def tracked_domains(self) -> list[str]:
        return self._cfg(CONF_TRACKED_DOMAINS, DEFAULT_TRACKED_DOMAINS)

    @property
    def min_days(self) -> int:
        return int(self._cfg(CONF_MIN_DAYS, DEFAULT_MIN_DAYS))

    @property
    def consistency_threshold(self) -> float:
        return float(self._cfg(CONF_CONSISTENCY_THRESHOLD, DEFAULT_CONSISTENCY_THRESHOLD))

    @property
    def jitter_minutes(self) -> int:
        return int(self._cfg(CONF_JITTER_MINUTES, DEFAULT_JITTER_MINUTES))

    # ── Stats ──────────────────────────────────────────────────────────────

    @property
    def days_recorded(self) -> int:
        all_dates: set[str] = set()
        for dates in self._seen_dates.values():
            all_dates.update(dates)
        return len(all_dates)

    @property
    def has_sufficient_data(self) -> bool:
        return self.days_recorded >= self.min_days

    @property
    def patterns_count(self) -> int:
        """Number of consistent patterns for today's weekday."""
        today = datetime.now().weekday()
        wd_str = str(today)
        weeks = len(self._seen_dates.get(wd_str, []))
        if weeks == 0:
            return 0
        counts: dict[tuple, int] = defaultdict(int)
        for evt in self._events:
            if evt["weekday"] == today:
                counts[(evt["bucket"], evt["entity_id"])] += 1
        return sum(1 for cnt in counts.values() if cnt / weeks >= self.consistency_threshold)

    @property
    def next_event(self) -> str:
        return self.player.next_event_description

    # ── Persistence ───────────────────────────────────────────────────────

    async def async_load(self) -> None:
        try:
            text = await asyncio.get_event_loop().run_in_executor(
                None, self._patterns_file.read_text
            )
            data = json.loads(text)
            self._events = data.get("events", [])
            self._seen_dates = data.get("seen_dates", {})
            _LOGGER.info(
                "HA Ghost: loaded %d events across %d days",
                len(self._events),
                self.days_recorded,
            )
        except Exception:
            self._events = []
            self._seen_dates = {}

    async def _save(self) -> None:
        payload = json.dumps(
            {
                "version": 1,
                "events": self._events[-DEFAULT_MAX_EVENTS:],
                "seen_dates": self._seen_dates,
            },
            ensure_ascii=False,
            indent=2,
        )
        await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: self._patterns_file.write_text(payload, encoding="utf-8"),
        )

    # ── Setup / Teardown ──────────────────────────────────────────────────

    async def async_start(self) -> None:
        """Start recording and presence watchers. Called on integration setup."""
        await self.async_load()
        self._start_recorder()
        self._start_presence_watchers()
        self.status = STATUS_IDLE if self.has_sufficient_data else STATUS_LEARNING
        _LOGGER.info(
            "HA Ghost: started — %d days recorded, sufficient=%s",
            self.days_recorded,
            self.has_sufficient_data,
        )

    async def async_stop(self) -> None:
        """Stop all activity. Called on integration unload."""
        if self._state_unsub:
            self._state_unsub()
            self._state_unsub = None
        for unsub in self._person_unsubs:
            unsub()
        self._person_unsubs.clear()
        if self._away_unsub:
            self._away_unsub()
            self._away_unsub = None
        await self.player.async_deactivate()

    # ── Recorder ──────────────────────────────────────────────────────────

    def _start_recorder(self) -> None:
        self._state_unsub = self.hass.bus.async_listen(
            EVENT_STATE_CHANGED, self._handle_state_changed
        )

    @callback
    def _handle_state_changed(self, event: Event) -> None:
        new_state = event.data.get("new_state")
        old_state = event.data.get("old_state")
        if not new_state or not old_state:
            return
        if new_state.state in ("unavailable", "unknown"):
            return
        if new_state.state == old_state.state:
            return

        entity_id: str = new_state.entity_id
        domain = entity_id.split(".")[0]

        if domain not in self.tracked_domains:
            return
        if domain in SAFE_EXCLUDE_DOMAINS:
            return

        # Never record while ghost is active — would pollute real patterns
        if self.player.is_active:
            return

        now = datetime.now()
        weekday = now.weekday()
        bucket = (now.hour * 60 + now.minute) // BUCKET_MINUTES

        self._events.append({
            "weekday": weekday,
            "bucket": bucket,
            "entity_id": entity_id,
            "domain": domain,
            "state": new_state.state,
            "attributes": self._extract_attributes(domain, dict(new_state.attributes)),
            "recorded_at": now.isoformat(),
        })

        # Track seen dates per weekday
        wd_str = str(weekday)
        date_str = now.strftime("%Y-%m-%d")
        if wd_str not in self._seen_dates:
            self._seen_dates[wd_str] = []
        if date_str not in self._seen_dates[wd_str]:
            self._seen_dates[wd_str].append(date_str)

        # Prune events beyond max_weeks window
        max_weeks = int(self._cfg(CONF_MAX_WEEKS, DEFAULT_MAX_WEEKS))
        cutoff = (now - timedelta(weeks=max_weeks)).isoformat()
        self._events = [e for e in self._events if e["recorded_at"] >= cutoff]
        cutoff_date = (now - timedelta(weeks=max_weeks)).strftime("%Y-%m-%d")
        for wd in self._seen_dates:
            self._seen_dates[wd] = [d for d in self._seen_dates[wd] if d >= cutoff_date]

        self.hass.async_create_task(self._save())
        self._notify()

    @staticmethod
    def _extract_attributes(domain: str, attrs: dict) -> dict:
        if domain == "light":
            result: dict = {}
            for key in ("brightness", "color_temp", "rgb_color", "color_mode"):
                if key in attrs:
                    result[key] = attrs[key]
            return result
        if domain == "media_player":
            result = {}
            if "volume_level" in attrs:
                result["volume_level"] = round(float(attrs["volume_level"]), 2)
            if "source" in attrs:
                result["source"] = attrs["source"]
            return result
        if domain == "cover":
            if "current_position" in attrs:
                return {"current_position": int(attrs["current_position"])}
        return {}

    # ── Presence detection ────────────────────────────────────────────────

    def _start_presence_watchers(self) -> None:
        person_entities: list[str] = self._cfg(CONF_PERSON_ENTITIES, [])
        away_entity: str = self._cfg(CONF_AWAY_ENTITY, "")

        for person in person_entities:
            unsub = async_track_state_change_event(
                self.hass, person, self._handle_person_state
            )
            self._person_unsubs.append(unsub)

        if away_entity:
            self._away_unsub = async_track_state_change_event(
                self.hass, away_entity, self._handle_away_entity_state
            )

    @callback
    def _handle_person_state(self, event: Event) -> None:
        """All persons away → activate. Any person home → deactivate."""
        person_entities: list[str] = self._cfg(CONF_PERSON_ENTITIES, [])
        if not person_entities:
            return

        states = [self.hass.states.get(p) for p in person_entities]
        if any(s is None for s in states):
            return

        all_away = all(s.state == STATE_NOT_HOME for s in states)
        any_home = any(s.state == STATE_HOME for s in states)

        if all_away and not self.player.is_active:
            _LOGGER.info("HA Ghost: all persons away — auto-activating")
            self.hass.async_create_task(self.async_activate())
        elif any_home and self.player.is_active:
            _LOGGER.info("HA Ghost: person came home — auto-deactivating")
            self.hass.async_create_task(self.async_deactivate())

    @callback
    def _handle_away_entity_state(self, event: Event) -> None:
        new_state = event.data.get("new_state")
        if not new_state:
            return
        if new_state.state in ("on", "true", "away") and not self.player.is_active:
            self.hass.async_create_task(self.async_activate())
        elif new_state.state in ("off", "false", "home") and self.player.is_active:
            self.hass.async_create_task(self.async_deactivate())

    # ── Services ──────────────────────────────────────────────────────────

    async def async_activate(self) -> None:
        if not self.has_sufficient_data:
            _LOGGER.warning(
                "HA Ghost: only %d/%d days recorded — cannot activate",
                self.days_recorded,
                self.min_days,
            )
            await self.hass.services.async_call(
                "persistent_notification",
                "create",
                {
                    "title": "HA Ghost — still learning",
                    "message": (
                        f"Ghost needs at least **{self.min_days} days** of patterns "
                        f"but only has **{self.days_recorded}** so far.\n\n"
                        "Keep using your devices normally and try again later."
                    ),
                    "notification_id": "ha_ghost_insufficient",
                },
            )
            return

        self.status = STATUS_ACTIVE
        await self.player.async_activate()
        self._notify()

        await self.hass.services.async_call(
            "persistent_notification",
            "create",
            {
                "title": "HA Ghost — active",
                "message": (
                    f"Your home is now simulating your presence.\n\n"
                    f"Based on **{self.days_recorded} days** of patterns — "
                    f"**{self.patterns_count}** behavioral patterns active today.\n\n"
                    "Run `ha_ghost.preview` to see the full schedule."
                ),
                "notification_id": "ha_ghost_active",
            },
        )

    async def async_deactivate(self) -> None:
        await self.player.async_deactivate()
        self.status = STATUS_IDLE if self.has_sufficient_data else STATUS_LEARNING
        self._notify()
        _LOGGER.info("HA Ghost: deactivated")

    async def async_clear_patterns(self) -> None:
        self._events = []
        self._seen_dates = {}
        await self._save()
        self.status = STATUS_LEARNING
        self._notify()
        await self.hass.services.async_call(
            "persistent_notification",
            "create",
            {
                "title": "HA Ghost — patterns cleared",
                "message": "All recorded patterns deleted. Ghost will start learning from scratch.",
                "notification_id": "ha_ghost_cleared",
            },
        )

    async def async_preview(self) -> None:
        schedule = self.player.build_schedule_preview()
        if not schedule:
            msg = (
                f"No schedule could be built for today.\n\n"
                f"**Recorded:** {self.days_recorded} days\n"
                f"**Required:** {self.min_days} days\n\n"
                "Keep using your devices and run preview again later."
            )
        else:
            lines = [
                f"• `{item['time'].strftime('%H:%M')}` — **{item['entity_id']}** → "
                f"`{item['state']}` *(seen {round(item['probability'] * 100)}% of the time)*"
                for item in schedule[:20]
            ]
            msg = (
                f"**Today's ghost schedule** ({len(schedule)} events, "
                f"based on {self.days_recorded} days):\n\n"
                + "\n".join(lines)
            )
            if len(schedule) > 20:
                msg += f"\n…and {len(schedule) - 20} more events"

        await self.hass.services.async_call(
            "persistent_notification",
            "create",
            {
                "title": "HA Ghost — today's schedule preview",
                "message": msg,
                "notification_id": "ha_ghost_preview",
            },
        )
