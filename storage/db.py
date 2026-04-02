"""SQLite storage layer for CillPill match data and opponent profiles."""

import json
import os
import sqlite3
import time
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "data" / "cillpill.db"
SCHEMA_PATH = Path(__file__).parent / "schema.sql"


def get_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def init_db():
    conn = get_connection()
    with open(SCHEMA_PATH) as f:
        conn.executescript(f.read())
    conn.close()


def write_match(match_id: int, map_name: str, started_at: str,
                opponents: list[str]) -> None:
    conn = get_connection()
    try:
        conn.execute(
            "INSERT OR IGNORE INTO matches (match_id, map_name, started_at, opponents) "
            "VALUES (?, ?, ?, ?)",
            (match_id, map_name, started_at, json.dumps(opponents))
        )
        conn.commit()
    except sqlite3.Error as e:
        print(f"[DB] Error writing match: {e}")
    finally:
        conn.close()


def finish_match(match_id: int, our_kills: int, our_deaths: int,
                 result: str) -> None:
    conn = get_connection()
    try:
        conn.execute(
            "UPDATE matches SET ended_at=?, our_kills=?, our_deaths=?, result=? "
            "WHERE match_id=?",
            (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
             our_kills, our_deaths, result, match_id)
        )
        conn.commit()
    except sqlite3.Error as e:
        print(f"[DB] Error finishing match: {e}")
    finally:
        conn.close()


def write_kill_events(events: list[dict]) -> None:
    if not events:
        return
    conn = get_connection()
    try:
        conn.executemany(
            "INSERT INTO kill_events "
            "(match_id, timestamp, killer, victim, weapon, killer_pos, victim_pos, distance) "
            "VALUES (:match_id, :timestamp, :killer, :victim, :weapon, "
            ":killer_pos, :victim_pos, :distance)",
            events
        )
        conn.commit()
    except sqlite3.Error as e:
        print(f"[DB] Error writing kill events: {e}")
    finally:
        conn.close()


def write_decision_batch(entries: list[dict]) -> None:
    if not entries:
        return
    conn = get_connection()
    try:
        conn.executemany(
            "INSERT INTO decision_log "
            "(timestamp, match_id, strategy, target, commentary, health, position) "
            "VALUES (:timestamp, :match_id, :strategy, :target, :commentary, "
            ":health, :position)",
            entries
        )
        conn.commit()
    except sqlite3.Error as e:
        print(f"[DB] Error writing decisions: {e}")
    finally:
        conn.close()


def load_profile(name: str) -> dict | None:
    conn = get_connection()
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
    finally:
        conn.close()


def save_profile(profile: dict) -> None:
    conn = get_connection()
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
    finally:
        conn.close()


def load_all_profiles() -> list[dict]:
    conn = get_connection()
    try:
        rows = conn.execute("SELECT * FROM opponent_profiles ORDER BY last_seen DESC").fetchall()
        result = []
        for row in rows:
            d = dict(row)
            d["weapon_kills"] = json.loads(d["weapon_kills"])
            result.append(d)
        return result
    except sqlite3.Error as e:
        print(f"[DB] Error loading profiles: {e}")
        return []
    finally:
        conn.close()


def get_matches(limit: int = 50) -> list[dict]:
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM matches ORDER BY started_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]
    except sqlite3.Error as e:
        print(f"[DB] Error loading matches: {e}")
        return []
    finally:
        conn.close()


def get_recent_decisions(limit: int = 50) -> list[dict]:
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM decision_log ORDER BY timestamp DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]
    except sqlite3.Error as e:
        print(f"[DB] Error loading decisions: {e}")
        return []
    finally:
        conn.close()


def get_kd_over_time() -> list[dict]:
    """Get cumulative K/D data per match for the learning curve chart."""
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT match_id, started_at, our_kills, our_deaths, result "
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
    finally:
        conn.close()
