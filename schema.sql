-- DnD Game schema (PostgreSQL)
-- Stores players, achievements, and game action logs.

CREATE TABLE IF NOT EXISTS players (
    id              SERIAL PRIMARY KEY,
    name            TEXT NOT NULL,
    character_id    TEXT NOT NULL,
    character_name  TEXT NOT NULL,
    hp              INTEGER NOT NULL,
    max_hp          INTEGER NOT NULL,
    mana            INTEGER NOT NULL,
    max_mana        INTEGER NOT NULL,
    luck            INTEGER NOT NULL,
    inventory       JSONB NOT NULL DEFAULT '[]'::jsonb,
    flags           JSONB NOT NULL DEFAULT '{}'::jsonb,
    current_step    INTEGER NOT NULL DEFAULT 1,
    is_alive        BOOLEAN NOT NULL DEFAULT TRUE,
    finished        BOOLEAN NOT NULL DEFAULT FALSE,
    ending          TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS achievements (
    id              SERIAL PRIMARY KEY,
    player_id       INTEGER NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    code            TEXT NOT NULL,
    title           TEXT NOT NULL,
    description     TEXT NOT NULL,
    unlocked_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT achievements_unique_per_player UNIQUE (player_id, code)
);

CREATE TABLE IF NOT EXISTS game_log (
    id              SERIAL PRIMARY KEY,
    player_id       INTEGER NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    step            INTEGER NOT NULL,
    scene_id        TEXT NOT NULL,
    action_text     TEXT NOT NULL,
    roll_raw        INTEGER,
    roll_modifier   INTEGER,
    roll_total      INTEGER,
    outcome         TEXT,
    hp_after        INTEGER,
    mana_after      INTEGER,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_achievements_player_id ON achievements(player_id);
CREATE INDEX IF NOT EXISTS idx_game_log_player_id ON game_log(player_id);
