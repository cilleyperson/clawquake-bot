"""Strategy engine: picks strategy based on opponent profiles, produces actions.

Uses server-side high-level commands (chase_enemy, aim_at_enemy, etc.) for
reliable engagement, combined with tactical movement for survivability.

    STRATEGY FLOW
    =============
    GameState + OpponentProfile
         |
         +-- health < 30? --> SURVIVAL (flee, seek items, dodge)
         |
         +-- no enemy visible? --> HUNT (chase_enemy, move_toward_enemy)
         |
         +-- profile.aggression > 0.7? --> DEFENSIVE_KITE (circle_strafe, retreat, punish)
         |
         +-- profile.prefers_close_range? --> RANGED_KITE (retreat, strafe_around_enemy)
         |
         +-- profile.avg_distance > 500? --> RUSH (chase_enemy, close fast, overwhelm)
         |
         +-- default --> BERSERKER (chase_enemy, aim_at_enemy, attack relentlessly)

    SERVER COMMANDS (high-level, handled by game server):
    =====================================================
    chase_enemy         -- pathfind toward nearest enemy
    move_toward_enemy   -- move directly toward nearest enemy
    aim_at_enemy        -- turn to face nearest enemy
    look_at_enemy       -- look at nearest enemy
    face_enemy          -- face nearest enemy
    attack              -- fire current weapon
    strafe_around_enemy -- circle-strafe the nearest enemy
    circle_strafe       -- circle-strafe movement
    dodge               -- dodge movement
    retreat / flee      -- move away from enemy
    move_to_nearest_item-- pathfind to nearest pickup
    pickup_nearest_item -- pick up nearest item
    weapon_1..9         -- switch to specific weapon
    rocket_jump         -- rocket jump
"""

import random

from brain.profiles import OpponentProfile


class StrategyEngine:
    SURVIVAL = "SURVIVAL"
    HUNT = "HUNT"
    DEFENSIVE_KITE = "DEFENSIVE_KITE"
    RANGED_KITE = "RANGED_KITE"
    RUSH = "RUSH"
    BERSERKER = "BERSERKER"

    STRATEGY_MAP = {
        "berserker": "BERSERKER",
        "defensive_kite": "DEFENSIVE_KITE",
        "ranged_kite": "RANGED_KITE",
        "rush": "RUSH",
        "adaptive": None,
    }

    def __init__(self, default_strategy: str = "adaptive"):
        self.default_strategy = default_strategy
        self.locked_strategy = self.STRATEGY_MAP.get(default_strategy)
        self.current_strategy = self.locked_strategy or self.BERSERKER
        self.current_target = None
        self.last_commentary = ""
        # Per-match tracking for mid-match adaptation
        self.match_kills = 0
        self.match_deaths = 0
        self.ticks_in_match = 0

    def decide(self, state, profile: OpponentProfile | None = None) -> list[str]:
        """Pick strategy, produce actions using server high-level commands."""
        actions = []
        enemy = state.nearest_enemy()
        enemy_name = enemy.get("name", "?") if enemy else None
        self.current_target = enemy_name
        self.ticks_in_match += 1

        nearest_dist = state.raw.get("nearest_enemy_distance")
        has_enemy_somewhere = nearest_dist is not None

        # 1. Survival: low health, prioritize staying alive
        if isinstance(state.health, (int, float)) and state.health < 30:
            self.current_strategy = self.SURVIVAL
            actions = self._survival(state, enemy, has_enemy_somewhere)
            self._commentary(state, enemy, profile, nearest_dist)
            return actions

        # 2. No enemy visible but we know one exists (nearest_enemy_distance)
        if not enemy:
            self.current_strategy = self.HUNT
            actions = self._hunt(has_enemy_somewhere, nearest_dist)
            self._commentary(state, enemy, profile, nearest_dist)
            return actions

        dist = enemy.get("_dist", float("inf"))

        # 3. Strategy selection
        if self.locked_strategy:
            self.current_strategy = self.locked_strategy
            actions = self._execute_strategy(self.locked_strategy, dist, state)
        elif profile and profile.matches_seen >= 1:
            if profile.aggression_score > 0.7:
                self.current_strategy = self.DEFENSIVE_KITE
                actions = self._defensive_kite(dist, state)
            elif profile.prefers_close_range:
                self.current_strategy = self.RANGED_KITE
                actions = self._ranged_kite(dist, state)
            elif profile.avg_engagement_distance > 500:
                self.current_strategy = self.RUSH
                actions = self._rush(dist, state)
            else:
                self.current_strategy = self.BERSERKER
                actions = self._berserker(dist, state)
        else:
            self.current_strategy = self.BERSERKER
            actions = self._berserker(dist, state)

        # Weapon management: pick best weapon for range
        wpn_action = self._pick_weapon(dist, state)
        if wpn_action:
            actions.insert(0, wpn_action)

        self._commentary(state, enemy, profile, nearest_dist)
        return actions

    def reset_match(self):
        """Call at match start to reset per-match counters."""
        self.match_kills = 0
        self.match_deaths = 0
        self.ticks_in_match = 0

    def _execute_strategy(self, strategy: str, dist: float, state) -> list[str]:
        dispatch = {
            self.BERSERKER: self._berserker,
            self.DEFENSIVE_KITE: self._defensive_kite,
            self.RANGED_KITE: self._ranged_kite,
            self.RUSH: self._rush,
        }
        fn = dispatch.get(strategy, self._berserker)
        return fn(dist, state)

    def _pick_weapon(self, dist: float, state) -> str | None:
        """Select weapon based on distance. Quake weapon IDs:
        2=machinegun, 3=shotgun, 4=grenade, 5=rocket, 6=lightning, 7=railgun, 8=plasma
        """
        ammo = state.raw.get("my_ammo", [])
        if not ammo or len(ammo) < 9:
            return None

        # Preference by range
        if dist < 200:
            # Close: lightning > shotgun > rocket > plasma
            for wpn_id in [6, 3, 5, 8]:
                if wpn_id < len(ammo) and ammo[wpn_id] > 0:
                    return f"weapon_{wpn_id}"
        elif dist < 500:
            # Mid: rocket > plasma > lightning > railgun
            for wpn_id in [5, 8, 6, 7]:
                if wpn_id < len(ammo) and ammo[wpn_id] > 0:
                    return f"weapon_{wpn_id}"
        else:
            # Long: railgun > rocket > machinegun
            for wpn_id in [7, 5, 2]:
                if wpn_id < len(ammo) and ammo[wpn_id] > 0:
                    return f"weapon_{wpn_id}"
        return None

    # ── Strategies ───────────────────────────────────────────────────────

    def _survival(self, state, enemy, has_enemy_somewhere) -> list[str]:
        """Low HP: flee, grab items, only fight if cornered."""
        actions = ["flee", "dodge"]
        # Try to pick up health items
        if random.random() < 0.6:
            actions.append("move_to_nearest_item")
        if enemy:
            # Fight back while retreating
            actions.extend(["aim_at_enemy", "attack"])
        if random.random() < 0.4:
            actions.append("jump")
        return actions

    def _hunt(self, has_enemy_somewhere, nearest_dist) -> list[str]:
        """No enemy visible: actively seek them out."""
        actions = []
        if has_enemy_somewhere:
            # Server knows where enemy is, use pathfinding
            actions.append("chase_enemy")
            actions.append("move_toward_enemy")
        else:
            # Nobody around, explore and pick up items
            actions.append("move_forward")
            if random.random() < 0.3:
                actions.append("turn_left" if random.random() < 0.5 else "turn_right")
            if random.random() < 0.4:
                actions.append("move_to_nearest_item")
        # Always be ready to shoot if someone appears
        if random.random() < 0.2:
            actions.append("attack")
        return actions

    def _berserker(self, dist: float, state) -> list[str]:
        """Maximum aggression: close distance, aim, fire constantly."""
        actions = ["aim_at_enemy"]
        if dist < 200:
            # In their face: circle-strafe and spam attack
            actions.extend(["attack", "attack", "strafe_around_enemy"])
            if random.random() < 0.3:
                actions.append("jump")
        elif dist < 500:
            # Closing in: chase while shooting
            actions.extend(["chase_enemy", "attack", "attack"])
            if random.random() < 0.3:
                actions.append("strafe_left" if random.random() < 0.5 else "strafe_right")
        else:
            # Far away: sprint to enemy
            actions.extend(["chase_enemy", "move_toward_enemy", "attack"])
        return actions

    def _defensive_kite(self, dist: float, state) -> list[str]:
        """Counter aggressive opponents: maintain distance, punish pushes."""
        actions = ["aim_at_enemy"]
        if dist < 200:
            # Too close: retreat while circle-strafing
            actions.extend(["retreat", "attack", "circle_strafe"])
            if random.random() < 0.3:
                actions.append("jump")
        elif dist < 400:
            # Good kiting range: strafe and shoot
            actions.extend(["attack", "strafe_around_enemy", "attack"])
            if random.random() < 0.3:
                actions.append("retreat")
        else:
            # They're far: hold position, fire
            actions.extend(["attack", "attack"])
            if random.random() < 0.3:
                actions.append("strafe_around_enemy")
        # Grab items while kiting
        if isinstance(state.health, (int, float)) and state.health < 60 and random.random() < 0.3:
            actions.append("move_to_nearest_item")
        return actions

    def _ranged_kite(self, dist: float, state) -> list[str]:
        """Counter close-range specialists: stay at distance, strafe."""
        actions = ["aim_at_enemy"]
        if dist < 300:
            # Way too close: flee and shoot
            actions.extend(["flee", "attack", "dodge"])
            if random.random() < 0.3:
                actions.append("jump")
        elif dist < 500:
            # Maintain distance
            actions.extend(["attack", "strafe_around_enemy"])
            if random.random() < 0.4:
                actions.append("retreat")
        else:
            # Good range: advance cautiously, keep shooting
            actions.extend(["attack", "attack"])
            if random.random() < 0.3:
                actions.append("move_toward_enemy")
        return actions

    def _rush(self, dist: float, state) -> list[str]:
        """Close distance fast, overwhelm at close range."""
        actions = ["aim_at_enemy"]
        if dist < 200:
            # In their face: maximum damage
            actions.extend(["attack", "attack", "attack", "circle_strafe"])
        elif dist < 500:
            # Closing: chase with shooting
            actions.extend(["chase_enemy", "attack", "dodge"])
            if random.random() < 0.3:
                actions.append("jump")
        else:
            # Sprint to enemy as fast as possible
            actions.extend(["chase_enemy", "move_toward_enemy", "chase_enemy"])
            if random.random() < 0.2:
                actions.append("attack")
        return actions

    # ── Commentary ───────────────────────────────────────────────────────

    def _commentary(self, state, enemy, profile, nearest_dist) -> None:
        parts = [f"[{self.current_strategy}]"]

        if enemy:
            dist = enemy.get("_dist", 0)
            name = enemy.get("name", "?")
            parts.append(f"Target: {name} @ {dist:.0f}u")
        elif nearest_dist:
            parts.append(f"Hunting (nearest: {nearest_dist:.0f}u)")

        if profile and profile.matches_seen > 0:
            parts.append(f"Profile: {profile.matches_seen}m")
            parts.append(f"aggr={profile.aggression_score:.2f}")
            if profile.prefers_close_range:
                parts.append("close-range")
            wr = profile.win_rate_against
            parts.append(f"WR:{wr:.0%}")

        parts.append(f"HP:{state.health}")

        self.last_commentary = " | ".join(parts)
