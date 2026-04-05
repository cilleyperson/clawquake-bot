#!/usr/bin/env python3
"""
CillPill Fleet Commander — Multi-bot ClawQuake adaptive combat system.

Runs multiple bots simultaneously via FleetCommander. Each bot has its own
WebSocket connection, action loop, and match tracker. All bots share one
ProfileStore for cross-bot opponent intelligence.

Config: bots.json (see bots.example.json)
Dashboard: uvicorn dashboard.app:app --port 8099 (separate process)
"""

import asyncio
import json
import math
import random
import signal
import ssl
import time

import httpx
import websockets

from config import load_config, STRATEGY_COLORS
from brain.profiles import ProfileStore
from fleet import BotInstance, FleetCommander
from storage import db

# Allow self-signed certificates from the game server
SSL_CONTEXT = ssl.create_default_context()
SSL_CONTEXT.check_hostname = False
SSL_CONTEXT.verify_mode = ssl.CERT_NONE

ACTION_INTERVAL = 0.15
DECISION_FLUSH_INTERVAL = 1.0


# ── Game State ───────────────────────────────────────────────────────────

class GameState:
    """Tracks the latest known game state."""

    def __init__(self):
        self.raw = {}
        self.health = 100
        self.armor = 0
        self.weapon = "unknown"
        self.position = [0, 0, 0]
        self.enemies = []
        self.items = []
        self.in_match = False
        self.last_update = 0

    def update(self, data: dict):
        self.raw = data
        self.health = data.get("my_health", data.get("health", self.health))
        self.armor = data.get("my_armor", data.get("armor", self.armor))
        self.weapon = data.get("my_weapon", data.get("weapon", self.weapon))
        pos = data.get("my_position", data.get("position", self.position))
        if pos:
            self.position = pos
        self.enemies = data.get("enemies", data.get("players", []))
        self.items = data.get("items", data.get("pickups", []))
        self.last_update = time.time()

        status = data.get("status", "")
        self.in_match = status not in ("waiting_for_connection", "waiting", "")

    def is_alive(self) -> bool:
        return isinstance(self.health, (int, float)) and self.health > 0

    def nearest_enemy(self) -> dict | None:
        if not self.enemies or not self.position:
            return None
        best = None
        best_dist = float("inf")
        for enemy in self.enemies:
            epos = enemy.get("position", enemy.get("pos"))
            if not epos:
                continue
            dist = math.dist(self.position[:3], epos[:3]) if len(epos) >= 3 else float("inf")
            if dist < best_dist:
                best_dist = dist
                best = {**enemy, "_dist": dist}
        return best


# ── HTTP Client ──────────────────────────────────────────────────────────

async def send_action(bot: BotInstance, action: str) -> bool:
    try:
        resp = await bot.client.post(
            bot.cfg.act_url, json={"action": action}, headers=bot.cfg.headers
        )
        return resp.status_code == 200
    except httpx.TimeoutException:
        print(f"[{bot.cfg.name}] Timeout sending {action}")
        return False
    except Exception as e:
        print(f"[{bot.cfg.name}] Error sending {action}: {type(e).__name__}: {e}")
        return False


async def observe(bot: BotInstance) -> dict:
    try:
        resp = await bot.client.get(bot.cfg.observe_url, headers=bot.cfg.headers)
        if resp.status_code == 200:
            return resp.json()
        print(f"[{bot.cfg.name}] Observe returned {resp.status_code}")
    except httpx.TimeoutException:
        print(f"[{bot.cfg.name}] Observe timeout")
    except Exception as e:
        print(f"[{bot.cfg.name}] Observe error: {type(e).__name__}: {e}")
    return {}


async def check_status(bot: BotInstance) -> dict:
    try:
        resp = await bot.client.get(bot.cfg.status_url, headers=bot.cfg.headers)
        if resp.status_code == 200:
            return resp.json()
    except Exception as e:
        print(f"[{bot.cfg.name}] Status error: {type(e).__name__}: {e}")
    return {}


async def set_ready(bot: BotInstance) -> dict:
    try:
        resp = await bot.client.post(bot.cfg.ready_url, headers=bot.cfg.headers)
        return resp.json()
    except Exception as e:
        return {"error": str(e)}


# ── Match Tracker ────────────────────────────────────────────────────────

class MatchTracker:
    """Tracks per-match data for a specific bot."""

    def __init__(self, bot_id: int, bot_name: str):
        self.bot_id = bot_id
        self.bot_name = bot_name
        self.match_id = None
        self.opponents = []
        self.kill_events = []
        self.our_kills = 0
        self.our_deaths = 0
        self.position_history: dict[str, list[tuple]] = {}

    def start_match(self, match_id: int, map_name: str, opponents: list[str],
                    started_at: str):
        self.match_id = match_id
        self.opponents = opponents
        self.kill_events = []
        self.our_kills = 0
        self.our_deaths = 0
        self.position_history = {}
        db.write_match(match_id, self.bot_id, self.bot_name, map_name,
                       started_at, opponents)
        print(f"[{self.bot_name}] Match #{match_id} on {map_name} "
              f"vs {', '.join(opponents)}")

    def record_kill(self, killer: str, victim: str, weapon: str,
                    our_pos: list, enemy_pos: list | None):
        distance = 0
        if our_pos and enemy_pos:
            try:
                distance = math.dist(our_pos[:3], enemy_pos[:3])
            except (ValueError, TypeError):
                pass

        event = {
            "match_id": self.match_id,
            "bot_id": self.bot_id,
            "timestamp": time.time(),
            "killer": killer,
            "victim": victim,
            "weapon": weapon,
            "killer_pos": json.dumps(our_pos[:3]) if our_pos else "[]",
            "victim_pos": json.dumps(enemy_pos[:3]) if enemy_pos else "[]",
            "distance": distance,
        }
        self.kill_events.append(event)

        if killer == self.bot_name:
            self.our_kills += 1
        elif victim == self.bot_name:
            self.our_deaths += 1

        print(f"  [{self.bot_name}] {killer} -> {victim} ({weapon}) "
              f"dist={distance:.0f}")

    def sample_positions(self, state: GameState):
        """Record distance to each visible enemy. Rolling 60s window."""
        now = time.time()
        for enemy in state.enemies:
            name = enemy.get("name", "")
            if not name:
                continue
            epos = enemy.get("position", enemy.get("pos"))
            if not epos or not state.position:
                continue
            try:
                dist = math.dist(state.position[:3], epos[:3])
            except (ValueError, TypeError):
                continue

            if name not in self.position_history:
                self.position_history[name] = []
            buf = self.position_history[name]
            buf.append((now, dist))
            cutoff = now - 60
            while buf and buf[0][0] < cutoff:
                buf.pop(0)

    def end_match(self, result: str, profile_store: ProfileStore):
        """Flush data to DB and update opponent profiles."""
        if not self.match_id:
            return

        db.write_kill_events(self.kill_events)
        db.finish_match(self.match_id, self.bot_id, self.our_kills,
                        self.our_deaths, result)

        for opp_name in self.opponents:
            profile = profile_store.get(opp_name)
            profile.update_from_match(
                self.kill_events,
                self.position_history.get(opp_name, []),
                self.bot_name,
            )
            profile_store.save(profile)
            print(
                f"  [{self.bot_name}] Profile: {opp_name}: "
                f"{profile.matches_seen} matches, "
                f"aggr={profile.aggression_score:.2f}, "
                f"WR={profile.win_rate_against:.0%}"
            )

        kd = f"{self.our_kills}/{self.our_deaths}"
        print(f"[{self.bot_name}] Match #{self.match_id} ended | "
              f"{result.upper()} | K/D: {kd}")
        self.match_id = None


# ── WebSocket Listener ───────────────────────────────────────────────────

async def ws_listener(bot: BotInstance, stop_event: asyncio.Event):
    state = bot.state
    tracker = bot.tracker
    profile_store = bot.profile_store
    cfg = bot.cfg
    backoff = 3

    while not stop_event.is_set():
        if not state.in_match:
            await asyncio.sleep(2)
            continue

        try:
            print(f"[{cfg.name}] WS connecting...")
            async with websockets.connect(
                cfg.ws_url,
                additional_headers={"X-Agent-Key": cfg.agent_key},
                ping_interval=15,
                ping_timeout=10,
                open_timeout=5,
                ssl=SSL_CONTEXT,
            ) as ws:
                print(f"[{cfg.name}] WS connected!")
                backoff = 3
                async for raw_msg in ws:
                    if stop_event.is_set():
                        break
                    try:
                        msg = json.loads(raw_msg)
                        msg_type = msg.get("type", "")

                        if msg_type in ("telemetry", "state_snapshot"):
                            state.update(msg.get("state", msg))
                            tracker.sample_positions(state)
                        elif msg_type == "game_state":
                            state.update(msg)
                            tracker.sample_positions(state)
                        elif msg_type == "event":
                            event_type = msg.get("event_type", "")
                            if event_type == "kill":
                                data = msg.get("data", {})
                                tracker.record_kill(
                                    data.get("killer", "?"),
                                    data.get("victim", "?"),
                                    data.get("weapon", "?"),
                                    state.position,
                                    None,
                                )
                            elif event_type == "match_started":
                                state.in_match = True
                            elif event_type == "match_ended":
                                if tracker.our_kills > tracker.our_deaths:
                                    result = "win"
                                elif tracker.our_kills < tracker.our_deaths:
                                    result = "loss"
                                else:
                                    result = "draw"
                                tracker.end_match(result, profile_store)
                                state.in_match = False
                                break
                        elif msg_type == "disconnected":
                            print(f"  [{cfg.name}] Disconnected from match")
                            tracker.end_match("incomplete", profile_store)
                            state.in_match = False
                            break
                        elif msg_type == "pong":
                            pass
                        else:
                            pass  # Ignore unknown message types
                    except json.JSONDecodeError:
                        print(f"  [{cfg.name}] Malformed WS message: "
                              f"{str(raw_msg)[:200]}")
        except websockets.exceptions.ConnectionClosed as e:
            print(f"[{cfg.name}] WS closed: {e}")
            # Connection closed likely means match ended
            if tracker.match_id:
                if tracker.our_kills > tracker.our_deaths:
                    result = "win"
                elif tracker.our_kills < tracker.our_deaths:
                    result = "loss"
                else:
                    result = "draw"
                tracker.end_match(result, profile_store)
                state.in_match = False
                print(f"[{cfg.name}] Match ended via WS close ({result})")
            backoff = 3  # Reset backoff after a full match
            continue  # Skip the backoff sleep, check for new match immediately
        except Exception as e:
            print(f"[{cfg.name}] WS error: {e}. Retrying in {backoff}s...")

        if not stop_event.is_set():
            await asyncio.sleep(backoff)
            backoff = min(backoff * 1.5, 15)


# ── Action Loop ──────────────────────────────────────────────────────────

async def action_loop(bot: BotInstance, stop_event: asyncio.Event):
    state = bot.state
    tracker = bot.tracker
    engine = bot.engine
    profile_store = bot.profile_store
    cfg = bot.cfg

    print(f"[{cfg.name}] Action loop started")
    decision_buffer = []
    last_flush = time.time()

    while not stop_event.is_set():
        # Poll observe if WS is stale
        if time.time() - state.last_update > 1.0:
            data = await observe(bot)
            if data:
                state.update(data)
                tracker.sample_positions(state)

        # Not in match: try to ready up
        if not state.in_match:
            await asyncio.sleep(2)
            result = await set_ready(bot)
            if "error" not in result and "detail" not in result:
                print(f"[{cfg.name}] Ready! {result}")
            continue

        # Get opponent profile for the nearest enemy
        enemy = state.nearest_enemy()
        profile = None
        if enemy:
            enemy_name = enemy.get("name", "")
            if enemy_name:
                profile = profile_store.get(enemy_name)

        # Decide and act
        actions = engine.decide(state, profile)
        for action in actions:
            await send_action(bot, action)

        # Buffer decision log entry
        decision_buffer.append({
            "timestamp": time.time(),
            "match_id": tracker.match_id,
            "bot_id": cfg.bot_id,
            "bot_name": cfg.name,
            "strategy": engine.current_strategy,
            "target": engine.current_target or "",
            "commentary": engine.last_commentary,
            "health": state.health if isinstance(state.health, int) else int(state.health or 0),
            "position": json.dumps(state.position[:3]),
        })

        # Flush buffer every DECISION_FLUSH_INTERVAL
        now = time.time()
        if now - last_flush >= DECISION_FLUSH_INTERVAL:
            db.write_decision_batch(decision_buffer)
            decision_buffer = []
            last_flush = now

        # Periodic status log
        if random.random() < 0.03:
            enemy_info = (f"target={engine.current_target}"
                          if engine.current_target else "no target")
            print(
                f"  [{cfg.name}/{engine.current_strategy}] "
                f"HP:{state.health} AR:{state.armor} "
                f"WPN:{state.weapon} {enemy_info}"
            )
            if profile:
                print(f"    {engine.last_commentary}")

        await asyncio.sleep(ACTION_INTERVAL)

    # Final flush
    if decision_buffer:
        db.write_decision_batch(decision_buffer)


# ── Idle Monitor ─────────────────────────────────────────────────────────

async def idle_monitor(bot: BotInstance, stop_event: asyncio.Event):
    state = bot.state
    tracker = bot.tracker
    profile_store = bot.profile_store
    cfg = bot.cfg

    while not stop_event.is_set():
        status = await check_status(bot)
        if status:
            elo = status.get("elo", "?")
            wins = status.get("wins", 0)
            losses = status.get("losses", 0)
            match_info = status.get("active_match")

            print(
                f"[{cfg.name}] ELO:{elo} W:{wins} L:{losses} "
                f"Match:{match_info is not None}"
            )

            # Detect match from status if WS missed the event
            if match_info and not tracker.match_id:
                state.in_match = True
                tracker.start_match(
                    match_info["match_id"],
                    match_info.get("map_name", "unknown"),
                    match_info.get("opponents", []),
                    match_info.get("started_at", ""),
                )

            # Detect match end: status shows no active match but tracker has one
            if not match_info and tracker.match_id:
                if tracker.our_kills > tracker.our_deaths:
                    result = "win"
                elif tracker.our_kills < tracker.our_deaths:
                    result = "loss"
                else:
                    result = "draw"
                tracker.end_match(result, profile_store)
                state.in_match = False
                print(f"[{cfg.name}] Match ended (detected by monitor: {result})")

        await asyncio.sleep(10)


# ── Main ─────────────────────────────────────────────────────────────────

async def main():
    configs = load_config()

    print("=" * 60)
    print("  CillPill Fleet Commander")
    print(f"  {len(configs)} bot(s) configured")
    print("  Dashboard: http://localhost:8099")
    print("=" * 60)

    for cfg in configs:
        print(f"  Bot #{cfg.bot_id}: {cfg.name} (strategy: {cfg.strategy})")
    print()

    # Initialize storage
    db.init_db()

    profile_store = ProfileStore()
    stop_event = asyncio.Event()

    # Load profiles for known opponents
    profiles = profile_store.all_profiles()
    if profiles:
        print(f"[FLEET] Loaded {len(profiles)} opponent profiles")

    fleet = FleetCommander(configs, profile_store)

    def shutdown(sig, frame):
        print("\n[FLEET] Shutting down...")
        # End any active matches
        for bot in fleet.bots.values():
            if bot.tracker.match_id:
                bot.tracker.end_match("incomplete", profile_store)
        stop_event.set()

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    # Initial status check for each bot
    for cfg in configs:
        async with httpx.AsyncClient(timeout=10, verify=False) as client:
            try:
                resp = await client.get(cfg.status_url, headers=cfg.headers)
                if resp.status_code == 200:
                    status = resp.json()
                    print(f"[{cfg.name}] Status: ELO={status.get('elo', '?')} "
                          f"W={status.get('wins', 0)} L={status.get('losses', 0)}")
            except Exception as e:
                print(f"[{cfg.name}] Initial status check failed: {e}")

    print(f"\n[FLEET] Starting {len(configs)} bot combat loops...\n")

    await fleet.run(
        stop_event,
        game_state_cls=GameState,
        match_tracker_cls=MatchTracker,
        ws_listener_fn=ws_listener,
        action_loop_fn=action_loop,
        idle_monitor_fn=idle_monitor,
    )

    db.close_db()
    print("[FLEET] Goodbye!")


if __name__ == "__main__":
    asyncio.run(main())
