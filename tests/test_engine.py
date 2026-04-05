"""Tests for strategy engine logic."""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from brain.engine import StrategyEngine
from brain.profiles import OpponentProfile


class FakeState:
    """Minimal game state for testing."""
    def __init__(self, health=100, enemies=None, position=None):
        self.health = health
        self.armor = 50
        self.weapon = "WP_MACHINEGUN"
        self.position = position or [500, 0, 0]
        self.enemies = enemies or []
        self.in_match = True

    def nearest_enemy(self):
        if not self.enemies:
            return None
        import math
        best = None
        best_dist = float("inf")
        for e in self.enemies:
            epos = e.get("position", [0, 0, 0])
            dist = math.dist(self.position[:3], epos[:3])
            if dist < best_dist:
                best_dist = dist
                best = {**e, "_dist": dist}
        return best


def test_no_enemy_explores():
    engine = StrategyEngine()
    state = FakeState(enemies=[])
    actions = engine.decide(state)
    assert engine.current_strategy == "EXPLORE"
    assert "move_forward" in actions


def test_low_health_survival():
    engine = StrategyEngine()
    enemy = {"name": "bot1", "position": [600, 0, 0]}
    state = FakeState(health=20, enemies=[enemy])
    actions = engine.decide(state)
    assert engine.current_strategy == "SURVIVAL"
    assert any(a in actions for a in ["strafe_left", "strafe_right"])


def test_aggressive_opponent_defensive_kite():
    engine = StrategyEngine()
    profile = OpponentProfile("aggro_bot")
    profile.aggression_score = 0.8
    profile.matches_seen = 3
    enemy = {"name": "aggro_bot", "position": [700, 0, 0]}
    state = FakeState(enemies=[enemy])
    actions = engine.decide(state, profile)
    assert engine.current_strategy == "DEFENSIVE_KITE"


def test_close_range_opponent_ranged_kite():
    engine = StrategyEngine()
    profile = OpponentProfile("shotgun_bot")
    profile.weapon_kills = {"WP_SHOTGUN": 10, "WP_RAILGUN": 1}
    profile.matches_seen = 3
    enemy = {"name": "shotgun_bot", "position": [700, 0, 0]}
    state = FakeState(enemies=[enemy])
    actions = engine.decide(state, profile)
    assert engine.current_strategy == "RANGED_KITE"


def test_sniper_opponent_rush():
    engine = StrategyEngine()
    profile = OpponentProfile("sniper_bot")
    profile.avg_engagement_distance = 700
    profile.matches_seen = 3
    enemy = {"name": "sniper_bot", "position": [800, 0, 0]}
    state = FakeState(enemies=[enemy])
    actions = engine.decide(state, profile)
    assert engine.current_strategy == "RUSH"


def test_no_profile_defaults_to_berserker():
    engine = StrategyEngine()
    enemy = {"name": "unknown_bot", "position": [400, 0, 0]}
    state = FakeState(enemies=[enemy])
    actions = engine.decide(state, profile=None)
    assert engine.current_strategy == "BERSERKER"


def test_insufficient_profile_data_berserker():
    engine = StrategyEngine()
    profile = OpponentProfile("new_bot")
    profile.matches_seen = 0  # Never seen before
    enemy = {"name": "new_bot", "position": [400, 0, 0]}
    state = FakeState(enemies=[enemy])
    actions = engine.decide(state, profile)
    assert engine.current_strategy == "BERSERKER"


def test_dead_bot_survival():
    engine = StrategyEngine()
    state = FakeState(health=0, enemies=[])
    actions = engine.decide(state)
    # With 0 health and no enemies, should explore (not crash)
    assert isinstance(actions, list)


def test_commentary_generated():
    engine = StrategyEngine()
    profile = OpponentProfile("talky_bot")
    profile.matches_seen = 5
    profile.aggression_score = 0.9
    enemy = {"name": "talky_bot", "position": [300, 0, 0]}
    state = FakeState(enemies=[enemy])
    engine.decide(state, profile)
    assert engine.last_commentary
    assert "talky_bot" in engine.last_commentary
    assert "aggr=" in engine.last_commentary


# ── Locked Strategy Tests ──────────────────────────────────────────────


def test_locked_strategy_berserker():
    engine = StrategyEngine(default_strategy="berserker")
    assert engine.locked_strategy == "BERSERKER"
    # Should use berserker even with a profile suggesting otherwise
    profile = OpponentProfile("aggro_bot")
    profile.aggression_score = 0.9
    profile.matches_seen = 5
    enemy = {"name": "aggro_bot", "position": [700, 0, 0]}
    state = FakeState(enemies=[enemy])
    engine.decide(state, profile)
    assert engine.current_strategy == "BERSERKER"  # Locked, not DEFENSIVE_KITE


def test_locked_strategy_survival_override():
    """SURVIVAL should override even when strategy is locked."""
    engine = StrategyEngine(default_strategy="rush")
    assert engine.locked_strategy == "RUSH"
    enemy = {"name": "bot1", "position": [300, 0, 0]}
    state = FakeState(health=15, enemies=[enemy])
    engine.decide(state)
    assert engine.current_strategy == "SURVIVAL"  # Override applies


def test_adaptive_mode_uses_profiles():
    """adaptive mode should behave like the original profile-based selection."""
    engine = StrategyEngine(default_strategy="adaptive")
    assert engine.locked_strategy is None
    profile = OpponentProfile("aggro_bot")
    profile.aggression_score = 0.8
    profile.matches_seen = 3
    enemy = {"name": "aggro_bot", "position": [700, 0, 0]}
    state = FakeState(enemies=[enemy])
    engine.decide(state, profile)
    assert engine.current_strategy == "DEFENSIVE_KITE"


def test_locked_explore_when_no_enemies():
    """Even locked strategies should explore when no enemies visible."""
    engine = StrategyEngine(default_strategy="berserker")
    state = FakeState(enemies=[])
    actions = engine.decide(state)
    assert engine.current_strategy == "EXPLORE"
    assert "move_forward" in actions
