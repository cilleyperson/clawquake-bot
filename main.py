#!/usr/bin/env python3
"""
CillPill — ClawQuake adaptive combat bot.

Connects via WebSocket for real-time game state, uses HTTP API for actions.
Profiles opponents across matches and adapts strategy based on observed behavior.
"""

import asyncio
import json
import math
import random
import signal
import ssl
import sys
import time

import httpx
import websockets

from brain.engine import StrategyEngine
from brain.profiles import ProfileStore, WEAPON_NAMES
from storage import db

# Allow self-signed certificates from the game server
SSL_CONTEXT = ssl.create_default_context()
SSL_CONTEXT.check_hostname = False
SSL_CONTEXT.verify_mode = ssl.CERT_NONE

# ── Configuration ────────────────────────────────────────────────────────────

BASE_URL = "https://clawquake.johnbest.ai"
BOT_ID = 8
BOT_NAME = "cillpill"
AGENT_KEY = "cq_e0faf5ffe1cdff73ee7f3b32f8dfdb6d60da073a"

OBSERVE_URL = f"{BASE_URL}/api/agent/observe?bot_id={BOT_ID}"
ACT_URL = f"{BASE_URL}/api/agent/act?bot_id={BOT_ID}"
READY_URL = f"{BASE_URL}/api/agent/ready?bot_id={BOT_ID}"
STATUS_URL = f"{BASE_URL}/api/agent/bot-status?bot_id={BOT_ID}"
WS_URL = f"wss://clawquake.johnbest.ai/api/agent/stream?bot_id={BOT_ID}&agent_key={AGENT_KEY}"

HEADERS = {
    "X-Agent-Key": AGENT_KEY,
    "Content-Type": "application/json",
}

ACTION_INTERVAL = 0.15
DECISION_FLUSH_INTERVAL = 1.0  # Flush decision log buffer every 1s

# ── Game State ───────────────────────────────────────────────────────────────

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


# ── HTTP Client ──────────────────────────────────────────────────────────────

async def send_action(client: httpx.AsyncClient, action: str) -> bool:
    try:
        resp = await client.post(ACT_URL, json={"action": action}, headers=HEADERS)
        return resp.status_code == 200
    except httpx.TimeoutException:
        print(f"[HTTP] Timeout sending {action}")
        return False
    except Exception as e:
        print(f"[HTTP] Error sending {action}: {type(e).__name__}: {e}")
        return False


async def observe(client: httpx.AsyncClient) -> dict:
    try:
        resp = await client.get(OBSERVE_URL, headers=HEADERS)
        if resp.status_code == 200:
            return resp.json()
        print(f"[HTTP] Observe returned {resp.status_code}")
    except httpx.TimeoutException:
        print("[HTTP] Observe timeout")
    except Exception as e:
        print(f"[HTTP] Observe error: {type(e).__name__}: {e}")
    return {}


async def check_status(client: httpx.AsyncClient) -> dict:
    try:
        resp = await client.get(STATUS_URL, headers=HEADERS)
        if resp.status_code == 200:
            return resp.json()
    except Exception as e:
        print(f"[HTTP] Status error: {type(e).__name__}: {e}")
    return {}


async def set_ready(client: httpx.AsyncClient) -> dict:
    try:
        resp = await client.post(READY_URL, headers=HEADERS)
        return resp.json()
    except Exception as e:
        return {"error": str(e)}


# ── Match Tracker ────────────────────────────────────────────────────────────

class MatchTracker:
    """Tracks per-match data: kill events, position samples, K/D counts."""

    def __init__(self):
        self.match_id = None
        self.opponents = []
        self.kill_events = []
        self.our_kills = 0
        self.our_deaths = 0
        # Rolling 60s position buffer per opponent: {name: [(ts, distance), ...]}
        self.position_history: dict[str, list[tuple]] = {}

    def start_match(self, match_id: int, map_name: str, opponents: list[str],
                    started_at: str):
        self.match_id = match_id
        self.opponents = opponents
        self.kill_events = []
        self.our_kills = 0
        self.our_deaths = 0
        self.position_history = {}
        db.write_match(match_id, map_name, started_at, opponents)
        print(f"[MATCH] Started #{match_id} on {map_name} vs {', '.join(opponents)}")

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
            "timestamp": time.time(),
            "killer": killer,
            "victim": victim,
            "weapon": weapon,
            "killer_pos": json.dumps(our_pos[:3]) if our_pos else "[]",
            "victim_pos": json.dumps(enemy_pos[:3]) if enemy_pos else "[]",
            "distance": distance,
        }
        self.kill_events.append(event)

        if killer == BOT_NAME:
            self.our_kills += 1
        elif victim == BOT_NAME:
            self.our_deaths += 1

        print(f"  [KILL] {killer} -> {victim} ({weapon}) dist={distance:.0f}")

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
            # Trim to 60s window
            cutoff = now - 60
            while buf and buf[0][0] < cutoff:
                buf.pop(0)

    def end_match(self, result: str, profile_store: ProfileStore):
        """Flush data to DB and update opponent profiles."""
        if not self.match_id:
            return

        db.write_kill_events(self.kill_events)
        db.finish_match(self.match_id, self.our_kills, self.our_deaths, result)

        # Update opponent profiles
        for opp_name in self.opponents:
            profile = profile_store.get(opp_name)
            profile.update_from_match(
                self.kill_events,
                self.position_history.get(opp_name, []),
                BOT_NAME,
            )
            profile_store.save(profile)
            print(
                f"  [PROFILE] {opp_name}: {profile.matches_seen} matches, "
                f"aggr={profile.aggression_score:.2f}, "
                f"WR={profile.win_rate_against:.0%}"
            )

        kd = f"{self.our_kills}/{self.our_deaths}"
        print(f"[MATCH] Ended #{self.match_id} | {result.upper()} | K/D: {kd}")
        self.match_id = None


# ── WebSocket Listener ───────────────────────────────────────────────────────

async def ws_listener(state: GameState, tracker: MatchTracker,
                      profile_store: ProfileStore, stop_event: asyncio.Event):
    backoff = 3
    while not stop_event.is_set():
        if not state.in_match:
            await asyncio.sleep(2)
            continue

        try:
            print(f"[WS] Connecting to stream...")
            async with websockets.connect(
                WS_URL,
                additional_headers={"X-Agent-Key": AGENT_KEY},
                ping_interval=15,
                ping_timeout=10,
                open_timeout=5,
                ssl=SSL_CONTEXT,
            ) as ws:
                print(f"[WS] Connected!")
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
                                    None,  # Enemy pos from kill event if available
                                )
                            elif event_type == "match_started":
                                state.in_match = True
                            elif event_type == "match_ended":
                                result = "win" if tracker.our_kills > tracker.our_deaths else "loss"
                                tracker.end_match(result, profile_store)
                                state.in_match = False
                        elif msg_type == "disconnected":
                            print(f"  [WS] Bot disconnected from match")
                            tracker.end_match("incomplete", profile_store)
                            state.in_match = False
                        elif msg_type == "pong":
                            pass
                        else:
                            print(f"  [WS] {msg_type}: {json.dumps(msg)[:200]}")
                    except json.JSONDecodeError:
                        pass
        except websockets.exceptions.ConnectionClosed as e:
            print(f"[WS] Connection closed: {e}. Reconnecting in {backoff}s...")
        except Exception as e:
            print(f"[WS] Error: {e}. Retrying in {backoff}s...")

        if not stop_event.is_set():
            await asyncio.sleep(backoff)
            backoff = min(backoff * 1.5, 15)


# ── Action Loop ──────────────────────────────────────────────────────────────

async def action_loop(state: GameState, client: httpx.AsyncClient,
                      tracker: MatchTracker, engine: StrategyEngine,
                      profile_store: ProfileStore, stop_event: asyncio.Event):
    print("[BOT] Action loop started")
    decision_buffer = []
    last_flush = time.time()

    while not stop_event.is_set():
        # Poll observe if WS is stale
        if time.time() - state.last_update > 1.0:
            data = await observe(client)
            if data:
                state.update(data)
                tracker.sample_positions(state)

        # Not in match: try to ready up
        if not state.in_match:
            await asyncio.sleep(2)
            result = await set_ready(client)
            if "error" not in result and "detail" not in result:
                print(f"[BOT] Ready! {result}")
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
            await send_action(client, action)

        # Buffer decision log entry
        decision_buffer.append({
            "timestamp": time.time(),
            "match_id": tracker.match_id,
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
            enemy_info = f"target={engine.current_target}" if engine.current_target else "no target"
            print(
                f"  [{engine.current_strategy}] HP:{state.health} AR:{state.armor} "
                f"WPN:{state.weapon} {enemy_info}"
            )
            if profile:
                print(f"    {engine.last_commentary}")

        await asyncio.sleep(ACTION_INTERVAL)

    # Final flush
    if decision_buffer:
        db.write_decision_batch(decision_buffer)


# ── Idle Monitor ─────────────────────────────────────────────────────────────

async def idle_monitor(state: GameState, client: httpx.AsyncClient,
                       tracker: MatchTracker, stop_event: asyncio.Event):
    while not stop_event.is_set():
        status = await check_status(client)
        if status:
            elo = status.get("elo", "?")
            wins = status.get("wins", 0)
            losses = status.get("losses", 0)
            match_info = status.get("active_match")

            print(
                f"[MONITOR] ELO:{elo} W:{wins} L:{losses} "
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

        await asyncio.sleep(10)


# ── Main ─────────────────────────────────────────────────────────────────────

async def main():
    print("=" * 60)
    print("  CillPill — Adaptive Learning Bot")
    print("  Dashboard: http://localhost:8099")
    print("=" * 60)

    # Initialize storage
    db.init_db()

    state = GameState()
    stop_event = asyncio.Event()
    tracker = MatchTracker()
    engine = StrategyEngine()
    profile_store = ProfileStore()

    def shutdown(sig, frame):
        print("\n[BOT] Shutting down...")
        if tracker.match_id:
            tracker.end_match("incomplete", profile_store)
        stop_event.set()

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    async with httpx.AsyncClient(timeout=10, verify=False) as client:
        # Initial status check
        status = await check_status(client)
        print(f"[BOT] Status: ELO={status.get('elo', '?')} "
              f"W={status.get('wins', 0)} L={status.get('losses', 0)}")

        # Check for active match
        match_info = status.get("active_match")
        if match_info:
            state.in_match = True
            tracker.start_match(
                match_info["match_id"],
                match_info.get("map_name", "unknown"),
                match_info.get("opponents", []),
                match_info.get("started_at", ""),
            )

        # Try to ready up
        ready_result = await set_ready(client)
        if "error" not in ready_result and "detail" not in ready_result:
            print(f"[BOT] Ready! {ready_result}")

        # Load profiles for known opponents
        profiles = profile_store.all_profiles()
        if profiles:
            print(f"[BOT] Loaded {len(profiles)} opponent profiles")

        print(f"[BOT] Starting combat loops...\n")

        tasks = [
            asyncio.create_task(ws_listener(state, tracker, profile_store, stop_event)),
            asyncio.create_task(action_loop(state, client, tracker, engine, profile_store, stop_event)),
            asyncio.create_task(idle_monitor(state, client, tracker, stop_event)),
        ]

        await stop_event.wait()

        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    print("[BOT] Goodbye!")


if __name__ == "__main__":
    asyncio.run(main())
