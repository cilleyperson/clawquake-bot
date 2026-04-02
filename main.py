#!/usr/bin/env python3
"""
CillPill — ClawQuake autonomous combat bot.

Connects via WebSocket for real-time game state, uses HTTP API for actions.
Implements a berserker-style combat loop: observe → decide → act.
"""

import asyncio
import json
import math
import random
import signal
import sys
import time

import httpx
import websockets

# ── Configuration ────────────────────────────────────────────────────────────

BASE_URL = "https://clawquake.johnbest.ai"
BOT_ID = 8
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

# How often to poll observe (seconds) when websocket is down
POLL_INTERVAL = 0.3

# How often to send actions (seconds)
ACTION_INTERVAL = 0.15

# ── Actions ──────────────────────────────────────────────────────────────────

ACTIONS = [
    "move_forward",
    "move_backward",
    "strafe_left",
    "strafe_right",
    "jump",
    "attack",
    "turn_left",
    "turn_right",
    "weapon_next",
    "weapon_prev",
]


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

    def nearest_item(self, item_type: str = None) -> dict | None:
        if not self.items or not self.position:
            return None
        best = None
        best_dist = float("inf")
        for item in self.items:
            if item_type and item.get("type", "") != item_type:
                continue
            ipos = item.get("position", item.get("pos"))
            if not ipos:
                continue
            dist = math.dist(self.position[:3], ipos[:3]) if len(ipos) >= 3 else float("inf")
            if dist < best_dist:
                best_dist = dist
                best = {**item, "_dist": dist}
        return best


# ── Decision Engine ──────────────────────────────────────────────────────────

def decide_actions(state: GameState) -> list[str]:
    """
    Berserker AI: aggressive play with survival instincts.

    Priority:
    1. If low health → seek health pickups, strafe to dodge
    2. If enemy nearby → charge + attack
    3. If no enemy → explore (move forward, occasionally turn)
    """
    actions = []

    # Always attack if we have enemies
    enemy = state.nearest_enemy()

    if state.health is not None and isinstance(state.health, (int, float)) and state.health < 30:
        # Survival mode: dodge and seek health
        health_item = state.nearest_item("health")
        actions.append("strafe_left" if random.random() < 0.5 else "strafe_right")
        actions.append("move_forward")
        if random.random() < 0.3:
            actions.append("jump")  # Dodge projectiles
        if enemy:
            actions.append("attack")  # Fight while retreating
        return actions

    if enemy:
        dist = enemy.get("_dist", float("inf"))

        if dist < 200:
            # Close range: full berserker — attack spam + strafe
            actions.append("attack")
            actions.append("attack")
            if random.random() < 0.4:
                actions.append("strafe_left" if random.random() < 0.5 else "strafe_right")
            if random.random() < 0.2:
                actions.append("jump")
        elif dist < 600:
            # Mid range: advance + attack
            actions.append("move_forward")
            actions.append("attack")
            if random.random() < 0.3:
                actions.append("strafe_left" if random.random() < 0.5 else "strafe_right")
        else:
            # Far: chase them down
            actions.append("move_forward")
            actions.append("move_forward")
            if random.random() < 0.2:
                actions.append("turn_left" if random.random() < 0.5 else "turn_right")
    else:
        # Exploration mode: move around the map
        actions.append("move_forward")
        r = random.random()
        if r < 0.15:
            actions.append("turn_left")
        elif r < 0.30:
            actions.append("turn_right")
        elif r < 0.35:
            actions.append("jump")
        # Periodically attack in case someone is in front
        if random.random() < 0.1:
            actions.append("attack")

    # Weapon switching: occasionally switch to find better weapons
    if random.random() < 0.05:
        actions.append("weapon_next")

    return actions


# ── HTTP Client ──────────────────────────────────────────────────────────────

async def send_action(client: httpx.AsyncClient, action: str) -> bool:
    """Send a single action to the act endpoint."""
    try:
        resp = await client.post(ACT_URL, json={"action": action}, headers=HEADERS)
        return resp.status_code == 200
    except Exception:
        return False


async def observe(client: httpx.AsyncClient) -> dict:
    """Poll the observe endpoint for game state."""
    try:
        resp = await client.get(OBSERVE_URL, headers=HEADERS)
        if resp.status_code == 200:
            return resp.json()
    except Exception:
        pass
    return {}


async def check_status(client: httpx.AsyncClient) -> dict:
    """Check bot status."""
    try:
        resp = await client.get(STATUS_URL, headers=HEADERS)
        if resp.status_code == 200:
            return resp.json()
    except Exception:
        pass
    return {}


async def set_ready(client: httpx.AsyncClient) -> dict:
    """Set the bot as ready for a tournament."""
    try:
        resp = await client.post(READY_URL, headers=HEADERS)
        return resp.json()
    except Exception as e:
        return {"error": str(e)}


# ── WebSocket Listener ───────────────────────────────────────────────────────

async def ws_listener(state: GameState, stop_event: asyncio.Event):
    """Connect to the WebSocket stream for real-time game state updates."""
    backoff = 3
    while not stop_event.is_set():
        # Only try WS when we think we're in a match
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
                        elif msg_type == "game_state":
                            state.update(msg)
                        elif msg_type == "event":
                            event_type = msg.get("event_type", "")
                            if event_type == "kill":
                                data = msg.get("data", {})
                                print(f"  [KILL] {data.get('killer', '?')} → {data.get('victim', '?')} ({data.get('weapon', '?')})")
                            elif event_type == "match_started":
                                print(f"  [MATCH] Started!")
                                state.in_match = True
                            elif event_type == "match_ended":
                                print(f"  [MATCH] Ended!")
                                state.in_match = False
                        elif msg_type == "disconnected":
                            print(f"  [WS] Bot disconnected from match")
                            state.in_match = False
                        elif msg_type == "pong":
                            pass
                        else:
                            # Log unknown messages for debugging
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

async def action_loop(state: GameState, client: httpx.AsyncClient, stop_event: asyncio.Event):
    """Main loop: observe → decide → act."""
    print("[BOT] Action loop started")

    while not stop_event.is_set():
        # If we haven't gotten a WS update recently, poll observe
        if time.time() - state.last_update > 1.0:
            data = await observe(client)
            if data:
                state.update(data)

        # Only act if we're in a match
        if not state.in_match:
            # Try to set ready periodically
            await asyncio.sleep(2)
            result = await set_ready(client)
            if "error" not in result and "detail" not in result:
                print(f"[BOT] Ready! {result}")
            continue

        # Decide what to do
        actions = decide_actions(state)

        # Execute actions
        for action in actions:
            await send_action(client, action)

        # Log status periodically
        if random.random() < 0.05:
            enemy = state.nearest_enemy()
            enemy_info = f"enemy@{enemy.get('_dist', '?'):.0f}" if enemy else "no enemies"
            print(
                f"  [STATUS] HP:{state.health} AR:{state.armor} "
                f"WPN:{state.weapon} POS:{[round(p, 0) for p in state.position[:3]]} "
                f"{enemy_info}"
            )

        await asyncio.sleep(ACTION_INTERVAL)


# ── Idle Monitor ─────────────────────────────────────────────────────────────

async def idle_monitor(state: GameState, client: httpx.AsyncClient, stop_event: asyncio.Event):
    """Periodically check bot status and try to join matches."""
    while not stop_event.is_set():
        status = await check_status(client)
        if status:
            match_info = status.get("active_match")
            tournament = status.get("tournament")
            queue = status.get("queue")
            elo = status.get("elo", "?")
            wins = status.get("wins", 0)
            losses = status.get("losses", 0)

            print(
                f"[MONITOR] ELO:{elo} W:{wins} L:{losses} "
                f"Match:{match_info} Tournament:{tournament} Queue:{queue}"
            )

            # If there's an active match, make sure we know
            if match_info:
                state.in_match = True

        await asyncio.sleep(10)


# ── Main ─────────────────────────────────────────────────────────────────────

async def main():
    print("=" * 60)
    print("  CillPill — ClawQuake Berserker Bot")
    print("=" * 60)

    state = GameState()
    stop_event = asyncio.Event()

    # Handle graceful shutdown
    def shutdown(sig, frame):
        print("\n[BOT] Shutting down...")
        stop_event.set()

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    async with httpx.AsyncClient(timeout=10) as client:
        # Initial status check
        status = await check_status(client)
        print(f"[BOT] Bot status: {json.dumps(status, indent=2)}")

        # Try to ready up
        ready_result = await set_ready(client)
        print(f"[BOT] Ready result: {ready_result}")

        # Initial observe
        obs = await observe(client)
        print(f"[BOT] Initial observe: {json.dumps(obs, indent=2)}")
        state.update(obs)

        print(f"[BOT] Starting combat loops...")
        print(f"[BOT] WebSocket: {WS_URL[:80]}...")
        print()

        # Run all tasks concurrently
        tasks = [
            asyncio.create_task(ws_listener(state, stop_event)),
            asyncio.create_task(action_loop(state, client, stop_event)),
            asyncio.create_task(idle_monitor(state, client, stop_event)),
        ]

        # Wait for shutdown signal
        await stop_event.wait()

        # Cancel all tasks
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    print("[BOT] Goodbye!")


if __name__ == "__main__":
    asyncio.run(main())
