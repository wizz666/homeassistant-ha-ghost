"""HA Ghost player — builds and executes the daily behavioral playback schedule."""
from __future__ import annotations

import logging
import random
from collections import defaultdict
from datetime import datetime, time, timedelta
from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_point_in_time

if TYPE_CHECKING:
    from .coordinator import HaGhostCoordinator

_LOGGER = logging.getLogger(__name__)


class GhostPlayer:
    """Builds a randomized schedule from recorded patterns and executes it."""

    def __init__(self, hass: HomeAssistant, coordinator: "HaGhostCoordinator") -> None:
        self.hass = hass
        self.coordinator = coordinator
        self._active = False
        self._scheduled_unsubs: list = []
        self._next_event_desc: str = "None"

    @property
    def is_active(self) -> bool:
        return self._active

    @property
    def next_event_description(self) -> str:
        return self._next_event_desc

    # ── Lifecycle ──────────────────────────────────────────────────────────

    async def async_activate(self) -> None:
        if self._active:
            return
        self._active = True
        self._schedule_today()
        self._schedule_midnight_rebuild()
        _LOGGER.info("HA Ghost: player activated")

    async def async_deactivate(self) -> None:
        self._active = False
        for unsub in self._scheduled_unsubs:
            unsub()
        self._scheduled_unsubs.clear()
        self._next_event_desc = "None"
        _LOGGER.info("HA Ghost: player deactivated")

    # ── Scheduling ─────────────────────────────────────────────────────────

    def _schedule_today(self) -> None:
        """Build today's schedule and register all timed callbacks."""
        schedule = self._build_schedule(apply_jitter=True, apply_probability=True)
        now = datetime.now()
        scheduled = 0

        for item in schedule:
            if item["time"] <= now:
                continue

            @callback
            def make_handler(evt: dict):
                async def handler(_dt: datetime) -> None:
                    if self._active:
                        await self._apply_state(evt)
                        self._refresh_next_event(schedule, datetime.now())
                return handler

            unsub = async_track_point_in_time(
                self.hass, make_handler(item), item["time"]
            )
            self._scheduled_unsubs.append(unsub)
            scheduled += 1

        self._refresh_next_event(schedule, now)
        _LOGGER.info("HA Ghost: scheduled %d events for today", scheduled)

    def _schedule_midnight_rebuild(self) -> None:
        """At 00:01 each day, rebuild the schedule for the new weekday."""
        tomorrow_midnight = datetime.combine(
            datetime.now().date() + timedelta(days=1),
            time(0, 1),
        )

        @callback
        def rebuild(_dt: datetime) -> None:
            if self._active:
                _LOGGER.info("HA Ghost: midnight rebuild for new day")
                self._schedule_today()
                self._schedule_midnight_rebuild()

        unsub = async_track_point_in_time(self.hass, rebuild, tomorrow_midnight)
        self._scheduled_unsubs.append(unsub)

    def _refresh_next_event(self, schedule: list[dict], now: datetime) -> None:
        upcoming = [i for i in schedule if i["time"] > now]
        if upcoming:
            first = upcoming[0]
            self._next_event_desc = (
                f"{first['entity_id']} → {first['state']} "
                f"at {first['time'].strftime('%H:%M')}"
            )
        else:
            self._next_event_desc = "No more events today"

    # ── Schedule builder ───────────────────────────────────────────────────

    def build_schedule_preview(self) -> list[dict]:
        """Build deterministic schedule (no jitter/probability) for preview."""
        return self._build_schedule(apply_jitter=False, apply_probability=False)

    def _build_schedule(
        self,
        apply_jitter: bool = True,
        apply_probability: bool = True,
    ) -> list[dict]:
        today = datetime.now().weekday()
        wd_str = str(today)
        coord = self.coordinator

        weeks = len(coord._seen_dates.get(wd_str, []))
        if weeks == 0:
            return []

        threshold = coord.consistency_threshold
        jitter_mins = coord.jitter_minutes

        # Group events by (bucket, entity_id)
        groups: dict[tuple, list[dict]] = defaultdict(list)
        for evt in coord._events:
            if evt["weekday"] == today:
                groups[(evt["bucket"], evt["entity_id"])].append(evt)

        schedule = []
        for (bucket, entity_id), occurrences in groups.items():
            probability = len(occurrences) / max(weeks, 1)
            if probability < threshold:
                continue

            # Probabilistic skip — reflects how often this actually happens
            if apply_probability and random.random() > min(probability, 1.0):
                continue
            # "Forgot" simulation — 8% chance to skip entirely (natural human behavior)
            if apply_probability and random.random() < 0.08:
                continue

            # Most common state (majority vote)
            state_counts: dict[str, int] = defaultdict(int)
            for o in occurrences:
                state_counts[o["state"]] += 1
            best_state = max(state_counts, key=lambda k: state_counts[k])

            # Merge attributes for the winning state
            attrs_for_state = [
                o.get("attributes", {})
                for o in occurrences
                if o["state"] == best_state
            ]
            merged_attrs = _merge_attributes(attrs_for_state)

            # Bucket → datetime
            bucket_minutes = bucket * coord.BUCKET_MINUTES
            action_time = datetime.combine(
                datetime.now().date(),
                time(bucket_minutes // 60, bucket_minutes % 60),
            )
            if apply_jitter:
                action_time += timedelta(minutes=random.randint(-jitter_mins, jitter_mins))

            schedule.append({
                "time": action_time,
                "entity_id": entity_id,
                "state": best_state,
                "attributes": merged_attrs,
                "probability": round(probability, 2),
            })

        schedule.sort(key=lambda x: x["time"])
        return schedule

    # ── State application ──────────────────────────────────────────────────

    async def _apply_state(self, item: dict) -> None:
        entity_id = item["entity_id"]
        state = item["state"]
        domain = entity_id.split(".")[0]
        attrs = item.get("attributes", {})

        # Build service call
        if domain == "cover":
            if state == "open":
                if "current_position" in attrs:
                    service, data = "set_cover_position", {
                        "entity_id": entity_id,
                        "position": attrs["current_position"],
                    }
                else:
                    service, data = "open_cover", {"entity_id": entity_id}
            elif state == "closed":
                service, data = "close_cover", {"entity_id": entity_id}
            else:
                return
        elif domain == "media_player":
            if state in ("playing", "on"):
                service, data = "turn_on", {"entity_id": entity_id}
            elif state in ("paused", "idle", "off"):
                service, data = "turn_off", {"entity_id": entity_id}
            else:
                return
        elif state == "on":
            service, data = "turn_on", {"entity_id": entity_id, **attrs}
        elif state == "off":
            service, data = "turn_off", {"entity_id": entity_id}
        else:
            _LOGGER.debug("HA Ghost: skipping unsupported state %s → %s", entity_id, state)
            return

        try:
            await self.hass.services.async_call(domain, service, data)
            _LOGGER.debug("HA Ghost: applied %s → %s", entity_id, state)
        except Exception as exc:  # noqa: BLE001
            _LOGGER.warning("HA Ghost: failed to apply %s → %s: %s", entity_id, state, exc)


def _merge_attributes(attrs_list: list[dict]) -> dict:
    """Average numeric attributes, take most recent for others."""
    if not attrs_list:
        return {}
    all_keys: set[str] = set()
    for a in attrs_list:
        all_keys.update(a.keys())
    merged: dict = {}
    for key in all_keys:
        values = [a[key] for a in attrs_list if key in a and a[key] is not None]
        if not values:
            continue
        if isinstance(values[0], (int, float)):
            merged[key] = int(sum(values) / len(values))
        elif isinstance(values[0], list):
            merged[key] = values[0]
        else:
            merged[key] = values[-1]
    return merged
