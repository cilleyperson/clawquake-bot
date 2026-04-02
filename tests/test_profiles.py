"""Tests for opponent profiling logic."""

import time
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from brain.profiles import OpponentProfile


def test_new_profile_defaults():
    p = OpponentProfile("testbot")
    assert p.matches_seen == 0
    assert p.aggression_score == 0.5
    assert p.kills_on_us == 0
    assert p.deaths_to_us == 0
    assert p.weapon_kills == {}


def test_update_from_match_counts_kills():
    p = OpponentProfile("enemy1")
    events = [
        {"killer": "enemy1", "victim": "cillpill", "weapon": "WP_ROCKET", "distance": 300},
        {"killer": "cillpill", "victim": "enemy1", "weapon": "WP_MACHINEGUN", "distance": 200},
        {"killer": "enemy1", "victim": "cillpill", "weapon": "WP_SHOTGUN", "distance": 100},
    ]
    p.update_from_match(events, [], "cillpill")
    assert p.kills_on_us == 2
    assert p.deaths_to_us == 1
    assert p.matches_seen == 1
    assert p.weapon_kills == {"WP_ROCKET": 1, "WP_SHOTGUN": 1}


def test_update_empty_events():
    p = OpponentProfile("enemy2")
    p.update_from_match([], [], "cillpill")
    assert p.matches_seen == 1
    assert p.kills_on_us == 0
    assert p.deaths_to_us == 0


def test_engagement_distance_computed():
    p = OpponentProfile("enemy3")
    events = [
        {"killer": "enemy3", "victim": "cillpill", "weapon": "WP_RAILGUN", "distance": 600},
        {"killer": "enemy3", "victim": "cillpill", "weapon": "WP_RAILGUN", "distance": 800},
    ]
    p.update_from_match(events, [], "cillpill")
    assert p.avg_engagement_distance > 0
    assert 600 <= p.avg_engagement_distance <= 800


def test_aggression_high_for_pusher():
    """An opponent consistently closing distance should have high aggression."""
    p = OpponentProfile("rusher")
    now = time.time()
    # Simulated position samples: distance decreasing over time
    positions = [
        (now - 10, 800),
        (now - 8, 700),
        (now - 6, 600),
        (now - 4, 500),
        (now - 2, 400),
        (now, 300),
    ]
    p.update_from_match([], positions, "cillpill")
    assert p.aggression_score > 0.5


def test_aggression_low_for_camper():
    """An opponent staying at the same distance should have low aggression."""
    p = OpponentProfile("camper")
    now = time.time()
    # Distance stays roughly the same
    positions = [
        (now - 10, 500),
        (now - 8, 510),
        (now - 6, 495),
        (now - 4, 505),
        (now - 2, 500),
        (now, 498),
    ]
    p.update_from_match([], positions, "cillpill")
    assert p.aggression_score <= 0.5


def test_aggression_with_insufficient_samples():
    """With < 2 samples, aggression should stay at default."""
    p = OpponentProfile("ghost")
    p.update_from_match([], [(time.time(), 500)], "cillpill")
    assert p.aggression_score == 0.5  # Default unchanged


def test_prefers_close_range():
    p = OpponentProfile("shotgunner")
    p.weapon_kills = {"WP_SHOTGUN": 10, "WP_RAILGUN": 2}
    assert p.prefers_close_range is True


def test_not_close_range():
    p = OpponentProfile("sniper")
    p.weapon_kills = {"WP_RAILGUN": 10, "WP_SHOTGUN": 1}
    assert p.prefers_close_range is False


def test_win_rate_no_data():
    p = OpponentProfile("newbie")
    assert p.win_rate_against == 0.5


def test_win_rate_computation():
    p = OpponentProfile("rival")
    p.kills_on_us = 3  # They killed us 3 times
    p.deaths_to_us = 7  # We killed them 7 times
    wr = p.win_rate_against
    assert wr == 0.7  # 7 / (3 + 7)


def test_to_dict_roundtrip():
    p = OpponentProfile("test")
    p.matches_seen = 5
    p.kills_on_us = 3
    p.weapon_kills = {"WP_ROCKET": 2}
    d = p.to_dict()
    p2 = OpponentProfile("test", d)
    assert p2.matches_seen == 5
    assert p2.kills_on_us == 3
    assert p2.weapon_kills == {"WP_ROCKET": 2}
