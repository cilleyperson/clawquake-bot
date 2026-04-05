"""Strategy engine: picks strategy based on opponent profiles, produces actions.

    STRATEGY FLOW
    ═════════════
    GameState + OpponentProfile
         │
         ├─ health < 30? ──▶ SURVIVAL (strafe, dodge, seek health)
         │
         ├─ no enemy? ──▶ EXPLORE (wander, look for fights)
         │
         ├─ profile.aggression > 0.7? ──▶ DEFENSIVE_KITE (maintain distance, punish)
         │
         ├─ profile.prefers_close_range? ──▶ RANGED_KITE (stay at 400+, strafe)
         │
         ├─ profile.avg_distance > 500? ──▶ RUSH (zigzag close, overwhelm)
         │
         └─ default ──▶ BERSERKER (original aggressive play)
"""

import math
import random
import time

from brain.profiles import OpponentProfile


class StrategyEngine:
    # Strategy names for logging
    SURVIVAL = "SURVIVAL"
    EXPLORE = "EXPLORE"
    DEFENSIVE_KITE = "DEFENSIVE_KITE"
    RANGED_KITE = "RANGED_KITE"
    RUSH = "RUSH"
    BERSERKER = "BERSERKER"

    # Map config strategy names to class constants
    STRATEGY_MAP = {
        "berserker": "BERSERKER",
        "defensive_kite": "DEFENSIVE_KITE",
        "ranged_kite": "RANGED_KITE",
        "rush": "RUSH",
        "adaptive": None,  # Use profile-based selection
    }

    def __init__(self, default_strategy: str = "adaptive"):
        self.default_strategy = default_strategy
        self.locked_strategy = self.STRATEGY_MAP.get(default_strategy)
        self.current_strategy = self.locked_strategy or self.BERSERKER
        self.current_target = None
        self.last_commentary = ""

    def decide(self, state, profile: OpponentProfile | None = None) -> list[str]:
        """Main entry point: pick strategy, produce actions, generate commentary.

        Returns list of action strings to send to the game server.
        If default_strategy is set (not "adaptive"), locks to that strategy
        but SURVIVAL override still applies when health < 30.
        """
        actions = []
        enemy = state.nearest_enemy()
        enemy_name = enemy.get("name", "?") if enemy else None
        self.current_target = enemy_name

        # 1. Survival mode: low health (ALWAYS applies, even when locked)
        if isinstance(state.health, (int, float)) and state.health < 30:
            self.current_strategy = self.SURVIVAL
            actions = self._survival(state, enemy)
            self._commentary(state, enemy, profile)
            return actions

        # 2. No enemies visible
        if not enemy:
            self.current_strategy = self.EXPLORE
            actions = self._explore()
            self._commentary(state, enemy, profile)
            return actions

        dist = enemy.get("_dist", float("inf"))

        # 3. Strategy selection: locked or profile-based
        if self.locked_strategy:
            # Locked to a specific strategy from config
            self.current_strategy = self.locked_strategy
            actions = self._execute_strategy(self.locked_strategy, dist)
        elif profile and profile.matches_seen >= 1:
            # Adaptive: profile-based selection
            if profile.aggression_score > 0.7:
                self.current_strategy = self.DEFENSIVE_KITE
                actions = self._defensive_kite(dist)
            elif profile.prefers_close_range:
                self.current_strategy = self.RANGED_KITE
                actions = self._ranged_kite(dist)
            elif profile.avg_engagement_distance > 500:
                self.current_strategy = self.RUSH
                actions = self._rush(dist)
            else:
                self.current_strategy = self.BERSERKER
                actions = self._berserker(dist)
        else:
            # No profile data: default berserker
            self.current_strategy = self.BERSERKER
            actions = self._berserker(dist)

        # Occasional weapon switch
        if random.random() < 0.05:
            actions.append("weapon_next")

        self._commentary(state, enemy, profile)
        return actions

    def _execute_strategy(self, strategy: str, dist: float) -> list[str]:
        """Dispatch to the named strategy method."""
        dispatch = {
            self.BERSERKER: self._berserker,
            self.DEFENSIVE_KITE: self._defensive_kite,
            self.RANGED_KITE: self._ranged_kite,
            self.RUSH: self._rush,
        }
        fn = dispatch.get(strategy, self._berserker)
        return fn(dist)

    def _survival(self, state, enemy) -> list[str]:
        actions = []
        actions.append("strafe_left" if random.random() < 0.5 else "strafe_right")
        actions.append("move_forward")
        if random.random() < 0.3:
            actions.append("jump")
        if enemy:
            actions.append("attack")
        return actions

    def _explore(self) -> list[str]:
        actions = ["move_forward"]
        r = random.random()
        if r < 0.15:
            actions.append("turn_left")
        elif r < 0.30:
            actions.append("turn_right")
        elif r < 0.35:
            actions.append("jump")
        if random.random() < 0.1:
            actions.append("attack")
        return actions

    def _berserker(self, dist: float) -> list[str]:
        """Original aggressive strategy."""
        actions = []
        if dist < 200:
            actions.extend(["attack", "attack"])
            if random.random() < 0.4:
                actions.append("strafe_left" if random.random() < 0.5 else "strafe_right")
            if random.random() < 0.2:
                actions.append("jump")
        elif dist < 600:
            actions.extend(["move_forward", "attack"])
            if random.random() < 0.3:
                actions.append("strafe_left" if random.random() < 0.5 else "strafe_right")
        else:
            actions.extend(["move_forward", "move_forward"])
            if random.random() < 0.2:
                actions.append("turn_left" if random.random() < 0.5 else "turn_right")
        return actions

    def _defensive_kite(self, dist: float) -> list[str]:
        """Counter aggressive opponents: maintain distance, punish their pushes."""
        actions = []
        if dist < 200:
            # Too close, back off while attacking
            actions.append("move_backward")
            actions.append("attack")
            actions.append("strafe_left" if random.random() < 0.5 else "strafe_right")
            if random.random() < 0.3:
                actions.append("jump")
        elif dist < 400:
            # Good kiting range: strafe and shoot
            actions.append("attack")
            actions.append("strafe_left" if random.random() < 0.5 else "strafe_right")
            if random.random() < 0.2:
                actions.append("move_backward")
        else:
            # They're far, hold position and fire
            actions.append("attack")
            if random.random() < 0.3:
                actions.append("strafe_left" if random.random() < 0.5 else "strafe_right")
        return actions

    def _ranged_kite(self, dist: float) -> list[str]:
        """Counter close-range specialists: stay at 400+ distance."""
        actions = []
        if dist < 300:
            # Way too close, flee
            actions.append("move_backward")
            actions.append("strafe_left" if random.random() < 0.5 else "strafe_right")
            actions.append("attack")
            if random.random() < 0.3:
                actions.append("jump")
        elif dist < 500:
            # Maintain distance, keep shooting
            actions.append("attack")
            if random.random() < 0.4:
                actions.append("move_backward")
            actions.append("strafe_left" if random.random() < 0.5 else "strafe_right")
        else:
            # They're far, advance cautiously
            actions.append("move_forward")
            actions.append("attack")
        return actions

    def _rush(self, dist: float) -> list[str]:
        """Counter snipers/long-range: close distance fast with zigzag."""
        actions = []
        if dist < 200:
            # In their face, go berserker
            actions.extend(["attack", "attack"])
            if random.random() < 0.3:
                actions.append("strafe_left" if random.random() < 0.5 else "strafe_right")
        elif dist < 500:
            # Close but not there yet, zigzag approach
            actions.append("move_forward")
            actions.append("attack")
            # Zigzag: alternate strafes
            actions.append("strafe_left" if random.random() < 0.5 else "strafe_right")
            if random.random() < 0.3:
                actions.append("jump")
        else:
            # Far away, sprint with zigzag
            actions.extend(["move_forward", "move_forward"])
            actions.append("strafe_left" if random.random() < 0.5 else "strafe_right")
            if random.random() < 0.2:
                actions.append("jump")
        return actions

    def _commentary(self, state, enemy, profile: OpponentProfile | None) -> None:
        """Generate human-readable explanation of current decision."""
        parts = [f"[{self.current_strategy}]"]

        if enemy:
            dist = enemy.get("_dist", 0)
            name = enemy.get("name", "?")
            parts.append(f"Target: {name} @ {dist:.0f}u")

        if profile and profile.matches_seen > 0:
            parts.append(f"Profile: {profile.matches_seen} matches seen")
            parts.append(f"aggr={profile.aggression_score:.2f}")
            if profile.prefers_close_range:
                parts.append("close-range specialist")
            wr = profile.win_rate_against
            parts.append(f"our WR: {wr:.0%}")

        parts.append(f"HP:{state.health}")

        self.last_commentary = " | ".join(parts)
