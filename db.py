"""PostgreSQL persistence layer.

The game uses PostgreSQL to store:
- players (current state / run history)
- achievements unlocked per player
- game_log (each action/roll)

If the database is unavailable, callers should catch DatabaseUnavailable
and decide how to proceed (the engine offers a no-persistence fallback).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import psycopg2
import psycopg2.extras

from game.config import DB, DBConfig
from game.models import PlayerState


SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schema.sql"


class DatabaseUnavailable(RuntimeError):
    """Raised when PostgreSQL cannot be reached."""


class Database:
    def __init__(self, config: DBConfig = DB):
        self.config = config
        self.conn = None

    # ------------------------------------------------------------------
    # Connection / lifecycle
    # ------------------------------------------------------------------
    def connect(self) -> None:
        try:
            self.conn = psycopg2.connect(self.config.dsn())
            self.conn.autocommit = False
        except Exception as exc:  # psycopg2.OperationalError etc.
            self.conn = None
            raise DatabaseUnavailable(
                f"Не удалось подключиться к PostgreSQL ({self.config.safe_dsn()}): {exc}"
            ) from exc

    def close(self) -> None:
        if self.conn is not None:
            try:
                self.conn.close()
            finally:
                self.conn = None

    def _ensure_conn(self) -> None:
        if self.conn is None or self.conn.closed:
            self.connect()

    def _cursor(self):
        self._ensure_conn()
        assert self.conn is not None
        return self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

    def init_schema(self) -> None:
        """Create tables if they do not exist."""
        self._ensure_conn()
        assert self.conn is not None
        schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
        try:
            with self.conn.cursor() as cur:
                cur.execute(schema_sql)
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    # ------------------------------------------------------------------
    # Players
    # ------------------------------------------------------------------
    def create_player(self, player: PlayerState) -> int:
        """Insert a new player row and return its id."""
        sql = """
            INSERT INTO players (
                name, character_id, character_name,
                hp, max_hp, mana, max_mana, luck,
                inventory, flags, current_step, is_alive, finished, ending
            ) VALUES (
                %(name)s, %(character_id)s, %(character_name)s,
                %(hp)s, %(max_hp)s, %(mana)s, %(max_mana)s, %(luck)s,
                %(inventory)s::jsonb, %(flags)s::jsonb, %(current_step)s,
                %(is_alive)s, %(finished)s, %(ending)s
            )
            RETURNING id;
        """
        payload = {
            "name": player.name,
            "character_id": player.character.id,
            "character_name": player.character.name,
            "hp": player.hp,
            "max_hp": player.max_hp,
            "mana": player.mana,
            "max_mana": player.max_mana,
            "luck": player.luck,
            "inventory": json.dumps(player.inventory_to_dicts(), ensure_ascii=False),
            "flags": json.dumps(player.flags, ensure_ascii=False),
            "current_step": player.current_step,
            "is_alive": player.is_alive,
            "finished": player.finished,
            "ending": player.ending,
        }
        try:
            with self._cursor() as cur:
                cur.execute(sql, payload)
                row = cur.fetchone()
            self.conn.commit()
            player.player_id = int(row["id"])
            return player.player_id
        except Exception:
            self.conn.rollback()
            raise

    def save_player(self, player: PlayerState) -> None:
        """Persist current player state."""
        if player.player_id is None:
            self.create_player(player)
            return
        sql = """
            UPDATE players
            SET hp = %(hp)s,
                max_hp = %(max_hp)s,
                mana = %(mana)s,
                max_mana = %(max_mana)s,
                luck = %(luck)s,
                inventory = %(inventory)s::jsonb,
                flags = %(flags)s::jsonb,
                current_step = %(current_step)s,
                is_alive = %(is_alive)s,
                finished = %(finished)s,
                ending = %(ending)s,
                updated_at = NOW()
            WHERE id = %(id)s;
        """
        payload = {
            "id": player.player_id,
            "hp": player.hp,
            "max_hp": player.max_hp,
            "mana": player.mana,
            "max_mana": player.max_mana,
            "luck": player.luck,
            "inventory": json.dumps(player.inventory_to_dicts(), ensure_ascii=False),
            "flags": json.dumps(player.flags, ensure_ascii=False),
            "current_step": player.current_step,
            "is_alive": player.is_alive,
            "finished": player.finished,
            "ending": player.ending,
        }
        try:
            with self._cursor() as cur:
                cur.execute(sql, payload)
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    # ------------------------------------------------------------------
    # Achievements
    # ------------------------------------------------------------------
    def unlock_achievement(
        self,
        player_id: int,
        code: str,
        title: str,
        description: str,
    ) -> bool:
        """Insert achievement if not already unlocked. Returns True if inserted."""
        sql = """
            INSERT INTO achievements (player_id, code, title, description)
            VALUES (%(player_id)s, %(code)s, %(title)s, %(description)s)
            ON CONFLICT (player_id, code) DO NOTHING
            RETURNING id;
        """
        try:
            with self._cursor() as cur:
                cur.execute(
                    sql,
                    {
                        "player_id": player_id,
                        "code": code,
                        "title": title,
                        "description": description,
                    },
                )
                row = cur.fetchone()
            self.conn.commit()
            return row is not None
        except Exception:
            self.conn.rollback()
            raise

    def list_achievements(self, player_id: int) -> list[dict[str, Any]]:
        sql = """
            SELECT code, title, description, unlocked_at
            FROM achievements
            WHERE player_id = %(player_id)s
            ORDER BY unlocked_at ASC;
        """
        try:
            with self._cursor() as cur:
                cur.execute(sql, {"player_id": player_id})
                rows = cur.fetchall()
            self.conn.commit()
            return [dict(r) for r in rows]
        except Exception:
            self.conn.rollback()
            raise

    # ------------------------------------------------------------------
    # Game log
    # ------------------------------------------------------------------
    def log_action(
        self,
        *,
        player_id: int,
        step: int,
        scene_id: str,
        action_text: str,
        roll_raw: int | None = None,
        roll_modifier: int | None = None,
        roll_total: int | None = None,
        outcome: str | None = None,
        hp_after: int | None = None,
        mana_after: int | None = None,
    ) -> None:
        sql = """
            INSERT INTO game_log (
                player_id, step, scene_id, action_text,
                roll_raw, roll_modifier, roll_total, outcome,
                hp_after, mana_after
            ) VALUES (
                %(player_id)s, %(step)s, %(scene_id)s, %(action_text)s,
                %(roll_raw)s, %(roll_modifier)s, %(roll_total)s, %(outcome)s,
                %(hp_after)s, %(mana_after)s
            );
        """
        payload = {
            "player_id": player_id,
            "step": step,
            "scene_id": scene_id,
            "action_text": action_text,
            "roll_raw": roll_raw,
            "roll_modifier": roll_modifier,
            "roll_total": roll_total,
            "outcome": outcome,
            "hp_after": hp_after,
            "mana_after": mana_after,
        }
        try:
            with self._cursor() as cur:
                cur.execute(sql, payload)
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    # ------------------------------------------------------------------
    # History / stats (nice to have)
    # ------------------------------------------------------------------
    def list_recent_players(self, limit: int = 10) -> list[dict[str, Any]]:
        sql = """
            SELECT id, name, character_name, hp, max_hp, is_alive, finished, ending,
                   current_step, created_at, updated_at
            FROM players
            ORDER BY created_at DESC
            LIMIT %(limit)s;
        """
        try:
            with self._cursor() as cur:
                cur.execute(sql, {"limit": limit})
                rows = cur.fetchall()
            self.conn.commit()
            return [dict(r) for r in rows]
        except Exception:
            self.conn.rollback()
            raise
