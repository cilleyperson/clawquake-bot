"""Opponent profiling: track how each enemy plays and build models over time."""

import json
import math
import time
from collections import defaultdict
from storage import db

# Weapon ID to name mapping (Quake 3 weapon IDs)
WEAPON_NAMES = {
    0: "WP_NONE", 1: "WP_GAUNTLET", 2: "WP_MACHINEGUN", 3: "WP_SHOTGUN",
    4: "WP_GRENADE", 5: "WP_ROCKET", 6: "WP_LIGHTNING", 7: "WP_RAILGUN",
    8: "WP_PLASMAGUN", 9: "WP_BFG",
}

CLOSE_RANGE_WEAPONS = {"WP_GAUNTLET", "WP_SHOTGUN", "WP_LIGHTNING"}


class OpponentProfile:
    def __init__(self, name: str, data: dict | None = None):
        self.name = name
        if data:
            self.matches_seen = data.get("matches_seen", 0)
            self.kills_on_us = data.get("kills_on_us", 0)
            self.deaths_to_us = data.get("deaths_to_us", 0)
            self.avg_engagement_distance = data.get("avg_engagement_distance", 0)
            self.weapon_kills = data.get("weapon_kills", {})
            self.aggression_score = data.get("aggression_score", 0.5)
            self.last_seen = data.get("last_seen", "")
        else:
            self.matches_seen = 0
            self.kills_on_us = 0
            self.deaths_to_us = 0
            self.avg_engagement_distance = 0
            self.weapon_kills = {}
            self.aggression_score = 0.5
            self.last_seen = ""

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "matches_seen": self.matches_seen,
            "kills_on_us": self.kills_on_us,
            "deaths_to_us": self.deaths_to_us,
            "avg_engagement_distance": round(self.avg_engagement_distance, 1),
            "weapon_kills": self.weapon_kills,
            "aggression_score": round(self.aggression_score, 3),
            "last_seen": self.last_seen,
        }

    def update_from_match(self, kill_events: list[dict],
                          position_history: list[tuple],
                          our_name: str) -> None:
        """Update profile from one match's worth of data.

        kill_events: list of {killer, victim, weapon, distance}
        position_history: list of (timestamp, their_distance_to_us)
        our_name: our bot's name for distinguishing kills/deaths
        """
        self.matches_seen += 1
        self.last_seen = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

        # Count kills and deaths
        for ev in kill_events:
            if ev.get("killer") == self.name and ev.get("victim") == our_name:
                self.kills_on_us += 1
                wpn = ev.get("weapon", "unknown")
                self.weapon_kills[wpn] = self.weapon_kills.get(wpn, 0) + 1
            elif ev.get("killer") == our_name and ev.get("victim") == self.name:
                self.deaths_to_us += 1

        # Update engagement distance from kill positions
        distances = [ev.get("distance", 0) for ev in kill_events
                     if ev.get("distance") and
                     (ev.get("killer") == self.name or ev.get("victim") == self.name)]
        if distances:
            # Weighted average: new data counts more as matches accumulate
            weight = min(len(distances) / (len(distances) + 5), 0.8)
            new_avg = sum(distances) / len(distances)
            if self.avg_engagement_distance > 0:
                self.avg_engagement_distance = (
                    (1 - weight) * self.avg_engagement_distance + weight * new_avg
                )
            else:
                self.avg_engagement_distance = new_avg

        # Compute aggression from position history
        self.aggression_score = self._compute_aggression(position_history)

    def _compute_aggression(self, position_history: list[tuple]) -> float:
        """Compute aggression score (0-1) from position distance samples.

        A "push" = opponent closing distance by >50 units in a 2-second window.
        Score = fraction of windows where a push occurred.
        """
        if len(position_history) < 2:
            return self.aggression_score  # Keep previous score

        pushes = 0
        windows = 0
        i = 0
        for j in range(1, len(position_history)):
            ts_j, dist_j = position_history[j]
            ts_i, dist_i = position_history[i]

            # Advance start pointer to maintain ~2s window
            while i < j and (ts_j - ts_i) > 2.5:
                i += 1
                ts_i, dist_i = position_history[i]

            if (ts_j - ts_i) >= 1.0:  # At least 1s of data
                windows += 1
                if dist_i - dist_j > 50:  # Closed 50+ units
                    pushes += 1

        if windows == 0:
            return self.aggression_score

        new_score = pushes / windows
        # Exponential moving average with previous score
        alpha = min(0.4, 1.0 / max(self.matches_seen, 1))
        return (1 - alpha) * self.aggression_score + alpha * new_score

    @property
    def prefers_close_range(self) -> bool:
        if not self.weapon_kills:
            return False
        close_kills = sum(self.weapon_kills.get(w, 0) for w in CLOSE_RANGE_WEAPONS)
        total_kills = sum(self.weapon_kills.values())
        return total_kills > 0 and close_kills / total_kills > 0.5

    @property
    def win_rate_against(self) -> float:
        total = self.kills_on_us + self.deaths_to_us
        if total == 0:
            return 0.5
        return self.deaths_to_us / total  # Our kills on them / total encounters


class ProfileStore:
    """Loads and saves opponent profiles to SQLite."""

    def __init__(self):
        self._cache: dict[str, OpponentProfile] = {}

    def get(self, name: str) -> OpponentProfile:
        if name in self._cache:
            return self._cache[name]
        try:
            data = db.load_profile(name)
        except Exception as e:
            print(f"[PROFILE] Error loading {name}: {e}")
            data = None
        profile = OpponentProfile(name, data)
        self._cache[name] = profile
        return profile

    def save(self, profile: OpponentProfile) -> None:
        self._cache[profile.name] = profile
        try:
            db.save_profile(profile.to_dict())
        except Exception as e:
            print(f"[PROFILE] Error saving {profile.name}: {e}")

    def all_profiles(self) -> list[OpponentProfile]:
        try:
            rows = db.load_all_profiles()
            for row in rows:
                name = row["name"]
                if name not in self._cache:
                    self._cache[name] = OpponentProfile(name, row)
            return list(self._cache.values())
        except Exception:
            return list(self._cache.values())
