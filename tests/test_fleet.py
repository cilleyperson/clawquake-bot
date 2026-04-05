"""Tests for fleet orchestration."""

import asyncio
import sys
from pathlib import Path
from unittest.mock import MagicMock, AsyncMock, patch

sys.path.insert(0, str(Path(__file__).parent.parent))

from config import BotConfig
from fleet import BotInstance, FleetCommander
from brain.engine import StrategyEngine
from brain.profiles import ProfileStore


def _make_config(bot_id=1, name="TestBot", strategy="berserker"):
    return BotConfig(
        bot_id=bot_id, name=name, agent_key="cq_test",
        strategy=strategy, base_url="https://example.com"
    )


class FakeGameState:
    def __init__(self):
        self.health = 100
        self.in_match = False
        self.last_update = 0


class FakeMatchTracker:
    def __init__(self, bot_id, bot_name):
        self.bot_id = bot_id
        self.bot_name = bot_name
        self.match_id = None


def test_bot_instance_from_config():
    cfg = _make_config()
    ps = ProfileStore()
    client = MagicMock()

    bot = BotInstance.from_config(cfg, ps, client, FakeGameState, FakeMatchTracker)

    assert bot.cfg.bot_id == 1
    assert bot.cfg.name == "TestBot"
    assert isinstance(bot.engine, StrategyEngine)
    assert bot.engine.locked_strategy == "BERSERKER"
    assert bot.client is client
    assert bot.profile_store is ps


def test_bot_instance_adaptive_strategy():
    cfg = _make_config(strategy="adaptive")
    ps = ProfileStore()
    client = MagicMock()

    bot = BotInstance.from_config(cfg, ps, client, FakeGameState, FakeMatchTracker)
    assert bot.engine.locked_strategy is None


def test_fleet_commander_creates_bots():
    configs = [
        _make_config(1, "Bot1", "berserker"),
        _make_config(2, "Bot2", "rush"),
        _make_config(3, "Bot3", "defensive_kite"),
    ]
    ps = ProfileStore()
    fleet = FleetCommander(configs, ps)

    assert len(fleet.configs) == 3
    assert fleet.profile_store is ps
    assert len(fleet.bots) == 0  # Bots created in run()


def test_fleet_stagger_delay():
    fleet = FleetCommander([], ProfileStore())
    assert fleet.READY_STAGGER_DELAY == 2.5
