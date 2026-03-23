# HA Ghost 👻

**Learns your home's behavioral patterns and simulates your presence when you're away.**

No cloud. No API key. No configuration files. Pure local pattern learning.

---

## How it works

HA Ghost silently watches how you use your home — when lights turn on, when you switch things off, when media plays. It stores these patterns per weekday and time-of-day.

When you're away, it replays your patterns with natural human variation:
- ±15 minutes of time randomization (configurable)
- Probabilistic events — it won't always turn every light on (you don't either)
- Occasional "forgot" behavior — 8% of events are naturally skipped
- Correct attributes — light brightness, color temperature, media volume

The result: your home looks and feels occupied, not like a blinking timer.

---

## Installation

### HACS (recommended)
1. Add this repository in HACS → Custom repositories
2. Install **HA Ghost**
3. Restart Home Assistant
4. Go to **Settings → Devices & Services → Add Integration** → search **HA Ghost**

### Manual
Copy `custom_components/ha_ghost/` to your `/config/custom_components/` directory and restart.

---

## Setup

During setup you choose:

| Setting | Description |
|---|---|
| **Domains to track** | Which entity types to learn (lights, switches, media players, etc.) |
| **Person entities** | HA `person.*` entities — ghost auto-activates when ALL are away |
| **Away override entity** | Optional `input_boolean` or `binary_sensor` to manually trigger ghost |

Advanced settings (in Options after setup):

| Setting | Default | Description |
|---|---|---|
| Minimum days | 7 | Days of data needed before ghost can activate |
| Time jitter | ±15 min | Randomization applied to each scheduled event |
| Consistency threshold | 30% | How often an event must occur to be included |

---

## Services

| Service | Description |
|---|---|
| `ha_ghost.activate` | Manually activate ghost mode |
| `ha_ghost.deactivate` | Stop ghost mode |
| `ha_ghost.preview` | Show today's planned simulation schedule |
| `ha_ghost.clear_patterns` | Reset all learned patterns |

---

## Sensors

| Entity | Description |
|---|---|
| `sensor.ha_ghost_status` | `learning` / `ready` / `active` |
| `sensor.ha_ghost_patterns` | Number of consistent patterns for today |

The **status sensor** includes attributes: `days_recorded`, `days_required`, `patterns_today`, `next_event`, `ghost_active`.

---

## Lovelace card

```yaml
type: entities
title: HA Ghost
entities:
  - entity: sensor.ha_ghost_status
    name: Status
  - entity: sensor.ha_ghost_patterns
    name: Patterns today
  - type: button
    name: Preview today
    action_name: Show
    tap_action:
      action: call-service
      service: ha_ghost.preview
  - type: button
    name: Activate ghost
    action_name: Activate
    tap_action:
      action: call-service
      service: ha_ghost.activate
  - type: button
    name: Deactivate ghost
    action_name: Deactivate
    tap_action:
      action: call-service
      service: ha_ghost.deactivate
```

---

## Automation example: auto-ghost when everyone leaves

```yaml
alias: Ghost — activate when everyone leaves
trigger:
  - platform: state
    entity_id: group.family
    to: not_home
action:
  - service: ha_ghost.activate
```

> Note: If you configure **Person entities** during setup, this happens automatically — no automation needed.

---

## What Ghost never touches

For safety, these domains are always excluded regardless of settings:
- `lock`, `alarm_control_panel`
- `camera`, `binary_sensor`, `sensor`
- `automation`, `script`, `scene`
- `person`, `device_tracker`

---

## Privacy

All data is stored locally in `/config/.ha_ghost_patterns.json`. Nothing is sent anywhere. No account required.

---

## Frequently asked questions

**How many days does ghost need before it works?**
7 days by default (configurable down to 3). It needs to see enough of your weekday patterns to simulate realistically.

**Will ghost undo my real state when I come home?**
No. Ghost stops scheduling new events when you arrive. Your home stays in whatever state it's in — which is already close to how you'd have it.

**What if my routines change?**
Run `ha_ghost.clear_patterns` and let it re-learn. It only keeps 4 weeks of history by default, so gradual routine changes are naturally handled.

**Can I see what it will do before activating?**
Yes — run `ha_ghost.preview` at any time for a full notification showing the day's schedule with timing and probabilities.
