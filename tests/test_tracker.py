"""Tests for MatchTracker with bot_id/bot_name params."""

import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))

from main import MatchTracker


def test_tracker_init():
    t = MatchTracker(bot_id=16, bot_name="TestBot")
    assert t.bot_id == 16
    assert t.bot_name == "TestBot"
    assert t.match_id is None
    assert t.our_kills == 0
    assert t.our_deaths == 0


def test_record_kill_uses_bot_name():
    t = MatchTracker(bot_id=16, bot_name="MyBot")
    t.match_id = 1

    t.record_kill("MyBot", "Enemy1", "WP_ROCKET", [0, 0, 0], [100, 0, 0])
    assert t.our_kills == 1
    assert t.our_deaths == 0

    t.record_kill("Enemy1", "MyBot", "WP_SHOTGUN", [100, 0, 0], [0, 0, 0])
    assert t.our_kills == 1
    assert t.our_deaths == 1


def test_record_kill_different_bot_name():
    """Kill events for other bots don't affect this tracker."""
    t = MatchTracker(bot_id=16, bot_name="MyBot")
    t.match_id = 1

    t.record_kill("OtherBot", "Enemy1", "WP_ROCKET", [0, 0, 0], [100, 0, 0])
    assert t.our_kills == 0
    assert t.our_deaths == 0


def test_kill_event_includes_bot_id():
    t = MatchTracker(bot_id=42, bot_name="FleetBot")
    t.match_id = 5

    t.record_kill("FleetBot", "Enemy", "WP_RAILGUN", [0, 0, 0], [500, 0, 0])
    assert len(t.kill_events) == 1
    assert t.kill_events[0]["bot_id"] == 42
    assert t.kill_events[0]["match_id"] == 5


@patch("main.db")
def test_start_match_passes_bot_info(mock_db):
    t = MatchTracker(bot_id=16, bot_name="TestBot")
    t.start_match(100, "dm_arena", ["Enemy1"], "2026-01-01T00:00:00Z")

    mock_db.write_match.assert_called_once_with(
        100, 16, "TestBot", "dm_arena", "2026-01-01T00:00:00Z", ["Enemy1"]
    )
    assert t.match_id == 100
