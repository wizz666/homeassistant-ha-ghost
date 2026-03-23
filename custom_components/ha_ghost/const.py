"""Constants for HA Ghost."""

DOMAIN = "ha_ghost"

CONF_TRACKED_DOMAINS = "tracked_domains"
CONF_PERSON_ENTITIES = "person_entities"
CONF_AWAY_ENTITY = "away_entity"
CONF_MIN_DAYS = "min_days"
CONF_JITTER_MINUTES = "jitter_minutes"
CONF_CONSISTENCY_THRESHOLD = "consistency_threshold"
CONF_MAX_WEEKS = "max_weeks"

DEFAULT_TRACKED_DOMAINS = ["light", "switch", "media_player"]
DEFAULT_MIN_DAYS = 7
DEFAULT_JITTER_MINUTES = 15
DEFAULT_CONSISTENCY_THRESHOLD = 0.30
DEFAULT_MAX_WEEKS = 4
DEFAULT_MAX_EVENTS = 5000

# 15-minute resolution → 96 buckets per day
BUCKET_MINUTES = 15

STATUS_IDLE = "idle"
STATUS_ACTIVE = "active"
STATUS_LEARNING = "learning"

# Domains that must never be touched by ghost playback
SAFE_EXCLUDE_DOMAINS = frozenset({
    "lock",
    "alarm_control_panel",
    "camera",
    "binary_sensor",
    "sensor",
    "person",
    "device_tracker",
    "automation",
    "script",
    "scene",
    "input_select",
    "number",
    "update",
})

SELECTABLE_DOMAINS = ["light", "switch", "media_player", "cover", "fan", "input_boolean"]
