PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;
PRAGMA busy_timeout=1500;
CREATE TABLE IF NOT EXISTS users(
    id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
    password TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('admin','fan'))
);
CREATE TABLE IF NOT EXISTS sessions(
    digest TEXT PRIMARY KEY, user_id INTEGER REFERENCES users, expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS matches(
    id TEXT PRIMARY KEY, state TEXT NOT NULL, due INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS balls(
    match_id TEXT REFERENCES matches, seq INTEGER, game INTEGER, innings INTEGER,
    payload TEXT NOT NULL, commentary TEXT NOT NULL, source TEXT NOT NULL,
    PRIMARY KEY(match_id,seq)
);
CREATE INDEX IF NOT EXISTS innings_log ON balls(match_id,game,innings,seq);
CREATE TABLE IF NOT EXISTS predictions(
    match_id TEXT REFERENCES matches, game INTEGER, innings INTEGER, over INTEGER,
    user_id INTEGER REFERENCES users, bucket TEXT CHECK(bucket IN ('0-5','6-10','11+')),
    points INTEGER, actual INTEGER, void INTEGER DEFAULT 0,
    PRIMARY KEY(match_id,game,innings,over,user_id)
);
CREATE INDEX IF NOT EXISTS user_history ON predictions(user_id,match_id,game DESC,innings DESC,over DESC);
CREATE TABLE IF NOT EXISTS chat(
    id INTEGER PRIMARY KEY, match_id TEXT REFERENCES matches, user_id INTEGER REFERENCES users,
    text TEXT NOT NULL, timestamp INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS chat_limit ON chat(user_id,timestamp);
CREATE TABLE IF NOT EXISTS summaries(
    match_id TEXT REFERENCES matches, game INTEGER, innings INTEGER, data TEXT NOT NULL,
    PRIMARY KEY(match_id,game,innings)
);
CREATE TABLE IF NOT EXISTS subscriptions(
    endpoint TEXT PRIMARY KEY, data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS llm_usage(
    day TEXT NOT NULL,
    priority TEXT NOT NULL,
    requests INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(day,priority)
);
CREATE TABLE IF NOT EXISTS llm_commentary_pool(
    match_id TEXT REFERENCES matches,
    label TEXT NOT NULL,
    line TEXT NOT NULL,
    source TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    last_used_seq INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(match_id,label,line)
);
CREATE TABLE IF NOT EXISTS llm_pool_refresh(
    match_id TEXT PRIMARY KEY REFERENCES matches,
    last_attempt TEXT,
    last_refresh TEXT
);
