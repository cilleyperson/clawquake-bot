# Architecture

This document describes the system design, data flow, and key decisions behind CillPill Fleet Commander.

## System Overview

The system uses a fleet-based multi-bot orchestration model. A single `FleetCommander` manages multiple `BotInstance` objects, each running two async coroutines on a shared event loop.

```
FleetCommander
├── BotInstance #1 (berserker)
│   ├── GameState          (health, armor, position, nearby players)
│   ├── MatchTracker       (score tracking, event buffering)
│   ├── StrategyEngine     (decision logic)
│   ├── httpx.AsyncClient  (server communication)
│   ├── action_loop        (decision + execution @ 6.7 Hz)
│   └── idle_monitor       (match detection @ 0.2 Hz)
├── BotInstance #2 (ranged_kite)
└── BotInstance #3 (rush)

Shared Resources:
├── ProfileStore           (in-memory opponent profiles)
└── SQLite database        (persistent match data)
```

## Execution Flow

### Startup Sequence

1. Load `bots.json` configuration
2. Initialize SQLite database with schema
3. Load opponent profiles from disk into memory
4. Create `FleetCommander` with configured bots
5. Upload custom strategy scripts to the ClawQuake server
6. Assign each bot its configured strategy
7. Stagger ready signals (2.5s delay between bots)
8. Spawn `action_loop` and `idle_monitor` coroutines per bot

### Action Loop (6.7 Hz)

Each bot runs an action loop every 0.15 seconds:

1. Poll the observe API to get current game state
2. If not in a match, send a ready signal and wait
3. If in a match:
   - Identify nearest opponent
   - Load opponent profile
   - Call `StrategyEngine.decide()` to choose actions
   - Send action commands to the server
   - Buffer the decision for logging
4. Every 1.0 second, flush the decision buffer to SQLite

### Idle Monitor (every 5 seconds)

- Polls the bot status API for match info
- Tracks cumulative score changes from the server
- Detects match start and end events
- Updates the `ProfileStore` with new opponent data

## Strategy Decision Tree

The `StrategyEngine` uses a cascading decision model:

```
1. LOW HEALTH (< 30)
   └── SURVIVAL: retreat, collect items, only engage if cornered

2. NO OPPONENT VISIBLE
   └── HUNT: move toward last known position, explore, collect items

3. OPPONENT VISIBLE + PROFILE DATA
   ├── Locked strategy (berserker/rush/kite)
   │   └── Execute the locked strategy directly
   └── Adaptive mode
       ├── High aggression opponent (> 0.7)  -->  DEFENSIVE_KITE
       ├── Close-range specialist            -->  RANGED_KITE
       ├── Long-range player (avg > 500u)    -->  RUSH
       └── Default                           -->  BERSERKER
```

### Weapon Selection

Weapons are chosen based on engagement distance:

| Range | Preferred Weapons |
|---|---|
| Close (< 200 units) | Lightning > Shotgun > Rocket |
| Medium (200-500 units) | Rocket > Plasma > Lightning |
| Long (> 500 units) | Railgun > Rocket > Machinegun |

## Opponent Profiling

The `ProfileStore` maintains per-opponent statistics that persist across matches:

- **Aggression Score** (0.0 to 1.0): Calculated from position-closing rate over 2.5-second sliding windows, EMA-smoothed
- **Engagement Distance**: Weighted rolling average of distances during encounters
- **Weapon Preference**: Histogram of weapons used for scoring, used to detect playstyle
- **Historical Record**: Career scores for/against each opponent

Profiles are stored in SQLite and loaded into memory at startup for fast access during the action loop.

## Server Communication

All communication with the ClawQuake server uses HTTP via `httpx.AsyncClient`:

| Endpoint | Method | Purpose |
|---|---|---|
| `/api/agent/observe` | GET | Current game state |
| `/api/agent/act` | POST | Send an action command |
| `/api/agent/ready` | POST | Signal readiness |
| `/api/agent/bot-status` | GET | Match info and ELO |
| `/api/strategies/custom/{name}` | PUT | Upload a strategy script |
| `/api/bots/{bot_id}` | PATCH | Assign a strategy |

Authentication uses the `X-Agent-Key` header with per-bot API keys.

### Server-Side Commands

The bot sends high-level commands that the server translates into game actions:

- Movement: `chase_enemy`, `retreat`, `strafe_around_enemy`, `move_to_nearest_item`
- Aiming: `aim_at_enemy`, `look_at_enemy`, `face_enemy`
- Engagement: `attack`, `dodge`, `rocket_jump`
- Weapons: `weapon_1` through `weapon_9`

## Database Schema

SQLite with WAL mode enabled for concurrent read access. Four tables:

- **matches** -- Match metadata (map, timestamps, scores, result)
- **score_events** -- Individual scoring events with positions and distances
- **opponent_profiles** -- Persistent per-opponent intelligence
- **decision_log** -- Strategy decisions made each tick (batched writes)

See `storage/schema.sql` for the full schema.

## Key Design Decisions

### Async Single Event Loop

All bots share one `asyncio` event loop rather than separate threads or processes. This simplifies shared state (ProfileStore) and reduces resource usage. Each bot runs two lightweight coroutines.

### Dual-Layer Decision Making

- **Client-side**: Strategy selection, opponent profiling, weapon choice
- **Server-side**: Movement execution, pathfinding, micro-adjustments

This separation lets the server handle low-level game mechanics while the client focuses on high-level tactics.

### Batched Database Writes

Decision log entries are buffered in memory and flushed every 1.0 second rather than written per tick. This reduces SQLite write contention when multiple bots are active.

### Staggered Bot Readiness

Bots signal readiness with a 2.5-second delay between each to avoid overwhelming the server and to spread them across different matches when possible.
