"""Fleet Commander: orchestrate multiple bot instances on a single asyncio event loop."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import httpx

from config import BotConfig
from brain.engine import StrategyEngine
from brain.profiles import ProfileStore

if TYPE_CHECKING:
    pass  # GameState and MatchTracker are in main.py, used via Any


@dataclass
class BotInstance:
    """One bot's complete runtime state."""
    cfg: BotConfig
    state: Any  # GameState from main.py
    tracker: Any  # MatchTracker from main.py
    engine: StrategyEngine
    client: httpx.AsyncClient
    profile_store: ProfileStore

    @classmethod
    def from_config(cls, cfg: BotConfig, profile_store: ProfileStore,
                    client: httpx.AsyncClient, game_state_cls, match_tracker_cls):
        """Create a BotInstance from config. Needs class references to avoid circular imports."""
        engine = StrategyEngine(default_strategy=cfg.strategy)
        state = game_state_cls()
        tracker = match_tracker_cls(bot_id=cfg.bot_id, bot_name=cfg.name)
        return cls(
            cfg=cfg,
            state=state,
            tracker=tracker,
            engine=engine,
            client=client,
            profile_store=profile_store,
        )


class FleetCommander:
    """Manages lifecycle of N bot instances on one asyncio event loop.

    FLEET ARCHITECTURE
    ══════════════════
    FleetCommander
        │
        ├─ BotInstance A (GameState, MatchTracker, StrategyEngine, httpx.Client)
        │   ├─ ws_listener coroutine
        │   ├─ action_loop coroutine
        │   └─ idle_monitor coroutine
        │
        ├─ BotInstance B ...
        └─ BotInstance C ...

    Shared: ProfileStore (in-memory), SQLite (on disk)
    """

    READY_STAGGER_DELAY = 2.5  # seconds between bot ready signals

    def __init__(self, configs: list[BotConfig], profile_store: ProfileStore):
        self.configs = configs
        self.profile_store = profile_store
        self.bots: dict[int, BotInstance] = {}

    async def run(self, stop_event: asyncio.Event,
                  game_state_cls, match_tracker_cls,
                  ws_listener_fn, action_loop_fn, idle_monitor_fn):
        """Create clients, build BotInstances, run all bot tasks.

        Takes function/class references to avoid circular imports between
        fleet.py and main.py.
        """
        clients = []
        try:
            # Create bot instances with their own httpx clients
            for cfg in self.configs:
                client = httpx.AsyncClient(timeout=10, verify=False)
                clients.append(client)
                bot = BotInstance.from_config(
                    cfg, self.profile_store, client,
                    game_state_cls, match_tracker_cls,
                )
                self.bots[cfg.bot_id] = bot
                print(f"[FLEET] Bot #{cfg.bot_id} '{cfg.name}' ready "
                      f"(strategy: {cfg.strategy})")

            # Staggered ready: ready up each bot with a delay
            await self._staggered_ready()

            # Spawn all bot coroutines
            tasks = []
            for bot in self.bots.values():
                tasks.append(asyncio.create_task(
                    ws_listener_fn(bot, stop_event),
                    name=f"ws-{bot.cfg.name}",
                ))
                tasks.append(asyncio.create_task(
                    action_loop_fn(bot, stop_event),
                    name=f"action-{bot.cfg.name}",
                ))
                tasks.append(asyncio.create_task(
                    idle_monitor_fn(bot, stop_event),
                    name=f"monitor-{bot.cfg.name}",
                ))

            print(f"[FLEET] {len(self.bots)} bots running, "
                  f"{len(tasks)} tasks spawned")

            await stop_event.wait()

            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

        finally:
            for client in clients:
                await client.aclose()

    async def _staggered_ready(self):
        """Signal ready for each bot with a delay between them."""
        for i, (bot_id, bot) in enumerate(self.bots.items()):
            if i > 0:
                await asyncio.sleep(self.READY_STAGGER_DELAY)
            try:
                resp = await bot.client.post(
                    bot.cfg.ready_url, headers=bot.cfg.headers
                )
                result = resp.json()
                if "error" not in result and "detail" not in result:
                    print(f"[FLEET] Bot '{bot.cfg.name}' ready! {result}")
                else:
                    print(f"[FLEET] Bot '{bot.cfg.name}' ready response: {result}")
            except Exception as e:
                print(f"[FLEET] Bot '{bot.cfg.name}' ready error: {e}")
