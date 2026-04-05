"""SQLite storage layer for CillPill fleet match data and opponent profiles."""

import json
import sqlite3
import time
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "data" / "cillpill.db"
SCHEMA_PATH = Path(__file__).parent / "schema.sql"

# Singleton connection
_conn: sqlite3.Connection | None = None


def _get_conn() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        _conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.execute("PRAGMA journal_mode=WAL")
        _conn.execute("PRAGMA busy_timeout=5000")
    return _conn


def init_db():
    conn = _get_conn()
    # Check for schema migration: only error if table exists but column is missing
    try:
        conn.execute("SELECT bot_id FROM matches LIMIT 1")
    except sqlite3.OperationalError as e:
        err_msg = str(e).lower()
        if "no such table" in err_msg:
            pass  # Fresh DB, table will be created below
        else:
            # Table exists but column is missing — old schema
            print("[DB] Schema outdated: missing bot_id columns.")
            print("[DB] Delete data/cillpill.db and restart to apply new schema.")
            import sys
            sys.exit(1)

    with open(SCHEMA_PATH) as f:
        conn.executescript(f.read())


def close_db():
    global _conn
    if _conn is not None:
        _conn.close()
        _conn = None


def write_match(match_id: int, bot_id: int, bot_name: str, map_name: str,
                started_at: str, opponents: list[str]) -> None:
    conn = _get_conn()
    try:
        conn.execute(
            "INSERT OR IGNORE INTO matches "
            "(match_id, bot_id, bot_name, map_name, started_at, opponents) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (match_id, bot_id, bot_name, map_name, started_at, json.dumps(opponents))
        )
        conn.commit()
    except sqlite3.Error as e:
        print(f"[DB] Error writing match: {e}")


def finish_match(match_id: int, bot_id: int, our_kills: int, our_deaths: int,
                 result: str) -> None:
    conn = _get_conn()
    try:
        conn.execute(
            "UPDATE matches SET ended_at=?, our_kills=?, our_deaths=?, result=? "
            "WHERE match_id=? AND bot_id=?",
            (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
             our_kills, our_deaths, result, match_id, bot_id)
        )
        conn.commit()
    except sqlite3.Error as e:
        print(f"[DB] Error finishing match: {e}")


def write_kill_events(events: list[dict]) -> None:
    if not events:
        return
    conn = _get_conn()
    try:
        conn.executemany(
            "INSERT INTO kill_events "
            "(match_id, bot_id, timestamp, killer, victim, weapon, "
            "killer_pos, victim_pos, distance) "
            "VALUES (:match_id, :bot_id, :timestamp, :killer, :victim, :weapon, "
            ":killer_pos, :victim_pos, :distance)",
            events
        )
        conn.commit()
    except sqlite3.Error as e:
        print(f"[DB] Error writing kill events: {e}")


def write_decision_batch(entries: list[dict]) -> None:
    if not entries:
        return
    conn = _get_conn()
    try:
        conn.executemany(
            "INSERT INTO decision_log "
            "(timestamp, match_id, bot_id, bot_name, strategy, target, "
            "commentary, health, position) "
            "VALUES (:timestamp, :match_id, :bot_id, :bot_name, :strategy, "
            ":target, :commentary, :health, :position)",
            entries
        )
        conn.commit()
    except sqlite3.Error as e:
        print(f"[DB] Error writing decisions: {e}")


def load_profile(name: str) -> dict | None:
    conn = _get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM opponent_profiles WHERE name=?", (name,)
        ).fetchone()
        if row:
            d = dict(row)
            d["weapon_kills"] = json.loads(d["weapon_kills"])
            return d
        return None
    except sqlite3.Error as e:
        print(f"[DB] Error loading profile for {name}: {e}")
        return None


def save_profile(profile: dict) -> None:
    conn = _get_conn()
    try:
        conn.execute(
            "INSERT INTO opponent_profiles "
            "(name, matches_seen, kills_on_us, deaths_to_us, avg_engagement_distance, "
            "weapon_kills, aggression_score, last_seen, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(name) DO UPDATE SET "
            "matches_seen=excluded.matches_seen, kills_on_us=excluded.kills_on_us, "
            "deaths_to_us=excluded.deaths_to_us, "
            "avg_engagement_distance=excluded.avg_engagement_distance, "
            "weapon_kills=excluded.weapon_kills, aggression_score=excluded.aggression_score, "
            "last_seen=excluded.last_seen, updated_at=excluded.updated_at",
            (profile["name"], profile["matches_seen"], profile["kills_on_us"],
             profile["deaths_to_us"], profile["avg_engagement_distance"],
             json.dumps(profile["weapon_kills"]), profile["aggression_score"],
             profile["last_seen"], time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        )
        conn.commit()
    except sqlite3.Error as e:
        print(f"[DB] Error saving profile for {profile['name']}: {e}")


def load_all_profiles() -> list[dict]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM opponent_profiles ORDER BY last_seen DESC"
        ).fetchall()
        result = []
        for row in rows:
            d = dict(row)
            d["weapon_kills"] = json.loads(d["weapon_kills"])
            result.append(d)
        return result
    except sqlite3.Error as e:
        print(f"[DB] Error loading profiles: {e}")
        return []


def get_matches(limit: int = 50) -> list[dict]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM matches ORDER BY started_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]
    except sqlite3.Error as e:
        print(f"[DB] Error loading matches: {e}")
        return []


def get_recent_decisions(limit: int = 50, bot_id: int | None = None) -> list[dict]:
    conn = _get_conn()
    try:
        if bot_id is not None:
            rows = conn.execute(
                "SELECT * FROM decision_log WHERE bot_id=? "
                "ORDER BY timestamp DESC LIMIT ?",
                (bot_id, limit)
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM decision_log ORDER BY timestamp DESC LIMIT ?",
                (limit,)
            ).fetchall()
        return [dict(r) for r in rows]
    except sqlite3.Error as e:
        print(f"[DB] Error loading decisions: {e}")
        return []


def get_kd_over_time() -> list[dict]:
    """Get cumulative K/D data per match for all bots."""
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT match_id, bot_id, bot_name, started_at, our_kills, our_deaths, result "
            "FROM matches WHERE result IS NOT NULL ORDER BY started_at"
        ).fetchall()
        result = []
        total_k, total_d = 0, 0
        for row in rows:
            d = dict(row)
            total_k += d["our_kills"] or 0
            total_d += d["our_deaths"] or 0
            d["cumulative_kills"] = total_k
            d["cumulative_deaths"] = total_d
            d["cumulative_kd"] = round(total_k / max(total_d, 1), 2)
            result.append(d)
        return result
    except sqlite3.Error as e:
        print(f"[DB] Error loading K/D data: {e}")
        return []


# ── Fleet Query Functions ────────────────────────────────────────────


def get_fleet_status() -> list[dict]:
    """Per-bot summary: K/D, match count, win rate, last strategy."""
    conn = _get_conn()
    try:
        rows = conn.execute("""
            SELECT bot_id, bot_name,
                   COUNT(*) as match_count,
                   SUM(COALESCE(our_kills, 0)) as total_kills,
                   SUM(COALESCE(our_deaths, 0)) as total_deaths,
                   SUM(CASE WHEN result='win' THEN 1 ELSE 0 END) as wins,
                   SUM(CASE WHEN result='loss' THEN 1 ELSE 0 END) as losses
            FROM matches
            WHERE result IS NOT NULL
            GROUP BY bot_id, bot_name
            ORDER BY total_kills DESC
        """).fetchall()
        result = []
        for r in rows:
            d = dict(r)
            # Get most recent strategy for this bot from decision_log
            strat_row = conn.execute(
                "SELECT strategy FROM decision_log WHERE bot_id=? "
                "ORDER BY timestamp DESC LIMIT 1", (d["bot_id"],)
            ).fetchone()
            d["last_strategy"] = dict(strat_row)["strategy"] if strat_row else "BERSERKER"
            result.append(d)
        return result
    except sqlite3.Error as e:
        print(f"[DB] Error loading fleet status: {e}")
        return []


def get_kd_over_time_by_bot() -> dict[int, list[dict]]:
    """K/D curves grouped by bot_id. Returns {bot_id: [match_data...]}."""
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT match_id, bot_id, bot_name, started_at, our_kills, our_deaths, result "
            "FROM matches WHERE result IS NOT NULL ORDER BY started_at"
        ).fetchall()
        by_bot: dict[int, list[dict]] = {}
        cumulative: dict[int, tuple[int, int]] = {}  # bot_id -> (kills, deaths)
        for row in rows:
            d = dict(row)
            bid = d["bot_id"]
            if bid not in cumulative:
                cumulative[bid] = (0, 0)
                by_bot[bid] = []
            k, de = cumulative[bid]
            k += d["our_kills"] or 0
            de += d["our_deaths"] or 0
            cumulative[bid] = (k, de)
            d["cumulative_kd"] = round(k / max(de, 1), 2)
            by_bot[bid].append(d)
        return by_bot
    except sqlite3.Error as e:
        print(f"[DB] Error loading K/D by bot: {e}")
        return {}


def get_head_to_head(bot_names: list[str]) -> list[dict]:
    """Find matches where own bots faced each other. Returns outcome records."""
    conn = _get_conn()
    try:
        all_matches = conn.execute(
            "SELECT match_id, bot_id, bot_name, our_kills, our_deaths, result, opponents "
            "FROM matches WHERE result IS NOT NULL"
        ).fetchall()
        results = []
        bot_name_set = set(bot_names)
        for row in all_matches:
            d = dict(row)
            opponents = json.loads(d.get("opponents") or "[]")
            # Check if any opponent is one of our own bots
            own_opponents = [o for o in opponents if o in bot_name_set]
            if own_opponents:
                d["own_opponents"] = own_opponents
                results.append(d)
        return results
    except sqlite3.Error as e:
        print(f"[DB] Error loading head-to-head: {e}")
        return []


def get_strategy_performance() -> list[dict]:
    """Win rate per strategy vs opponent archetype.

    Archetype is derived from opponent_profiles: aggressive (>0.7), close-range,
    sniper (avg_dist>500), or default.
    """
    conn = _get_conn()
    try:
        # Build archetype map from profiles
        profiles = conn.execute(
            "SELECT name, aggression_score, avg_engagement_distance, weapon_kills "
            "FROM opponent_profiles"
        ).fetchall()
        archetype_map = {}
        close_range_weapons = {"WP_GAUNTLET", "WP_SHOTGUN", "WP_LIGHTNING"}
        for p in profiles:
            pd = dict(p)
            name = pd["name"]
            wpn_kills = json.loads(pd["weapon_kills"] or "{}")
            close_kills = sum(wpn_kills.get(w, 0) for w in close_range_weapons)
            total_kills = sum(wpn_kills.values()) if wpn_kills else 0

            if pd["aggression_score"] > 0.7:
                archetype_map[name] = "aggressive"
            elif total_kills > 0 and close_kills / total_kills > 0.5:
                archetype_map[name] = "close_range"
            elif pd["avg_engagement_distance"] > 500:
                archetype_map[name] = "sniper"
            else:
                archetype_map[name] = "default"

        # Get match results with strategy from most recent decision_log entry
        matches = conn.execute("""
            SELECT m.match_id, m.bot_id, m.bot_name, m.result, m.opponents,
                   (SELECT d.strategy FROM decision_log d
                    WHERE d.match_id = m.match_id AND d.bot_id = m.bot_id
                    ORDER BY d.timestamp DESC LIMIT 1) as strategy
            FROM matches m
            WHERE m.result IN ('win', 'loss')
        """).fetchall()

        results = []
        for row in matches:
            d = dict(row)
            opponents = json.loads(d.get("opponents") or "[]")
            strategy = d.get("strategy") or "unknown"
            for opp in opponents:
                archetype = archetype_map.get(opp, "unknown")
                results.append({
                    "strategy": strategy,
                    "archetype": archetype,
                    "result": d["result"],
                    "bot_name": d["bot_name"],
                })
        return results
    except sqlite3.Error as e:
        print(f"[DB] Error loading strategy performance: {e}")
        return []
