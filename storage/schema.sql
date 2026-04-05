CREATE TABLE IF NOT EXISTS matches (
    match_id INTEGER PRIMARY KEY,
    bot_id INTEGER,
    bot_name TEXT,
    map_name TEXT,
    started_at TEXT,
    ended_at TEXT,
    our_kills INTEGER DEFAULT 0,
    our_deaths INTEGER DEFAULT 0,
    result TEXT,  -- 'win', 'loss', 'incomplete'
    opponents TEXT  -- JSON array of opponent names
);

CREATE TABLE IF NOT EXISTS kill_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    match_id INTEGER,
    bot_id INTEGER,
    timestamp REAL,
    killer TEXT,
    victim TEXT,
    weapon TEXT,
    killer_pos TEXT,  -- JSON array
    victim_pos TEXT,  -- JSON array
    distance REAL,
    FOREIGN KEY (match_id) REFERENCES matches(match_id)
);

CREATE TABLE IF NOT EXISTS opponent_profiles (
    name TEXT PRIMARY KEY,
    matches_seen INTEGER DEFAULT 0,
    kills_on_us INTEGER DEFAULT 0,
    deaths_to_us INTEGER DEFAULT 0,
    avg_engagement_distance REAL DEFAULT 0,
    weapon_kills TEXT DEFAULT '{}',  -- JSON: weapon -> count
    aggression_score REAL DEFAULT 0.5,
    last_seen TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS decision_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp REAL,
    match_id INTEGER,
    bot_id INTEGER,
    bot_name TEXT,
    strategy TEXT,
    target TEXT,
    commentary TEXT,
    health INTEGER,
    position TEXT  -- JSON array
);
