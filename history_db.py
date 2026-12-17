"""Small Postgres store for workspace activity history."""

from __future__ import annotations

import json
import logging
import os
import re
from contextlib import contextmanager
from pathlib import Path

logger = logging.getLogger(__name__)

_SCHEMA_READY = False
_LAST_DB_ERROR = ""
_INIT_SQL = Path(__file__).resolve().parent / "db" / "init.sql"

DEFAULT_DATABASE_URL = "postgresql://change_users:change_users@127.0.0.1:5435/change_users_role"


def load_env_file():
    env_path = Path(__file__).with_name(".env")
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _env_file_value(name: str) -> str:
    env_path = Path(__file__).with_name(".env")
    if not env_path.exists():
        return ""
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key.strip() == name:
            return value.strip().strip('"').strip("'")
    return ""


def database_url():
    """Use the project .env value when it differs from a value cached at startup."""
    load_env_file()
    file_url = _env_file_value("DATABASE_URL")
    env_url = (os.environ.get("DATABASE_URL") or "").strip()
    if file_url and file_url != env_url:
        return file_url
    return env_url or file_url or DEFAULT_DATABASE_URL


def _safe_db_error(exc: Exception) -> str:
    text = re.sub(r"://[^/\s:]+:[^@/\s]+@", "://", str(exc))
    return text.strip() or exc.__class__.__name__


def _connect():
    import psycopg

    return psycopg.connect(database_url(), connect_timeout=3)


@contextmanager
def _connection():
    conn = _connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def ensure_schema():
    global _SCHEMA_READY, _LAST_DB_ERROR
    if _SCHEMA_READY:
        return True
    try:
        sql = _INIT_SQL.read_text(encoding="utf-8") if _INIT_SQL.exists() else ""
        with _connection() as conn:
            with conn.cursor() as cur:
                if sql.strip():
                    cur.execute(sql)
                else:
                    cur.execute(
                        """
                        CREATE TABLE IF NOT EXISTS activity_log (
                          id BIGSERIAL PRIMARY KEY,
                          created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                          actor_username TEXT NOT NULL DEFAULT '',
                          actor_full_name TEXT NOT NULL DEFAULT '',
                          organization TEXT NOT NULL DEFAULT '',
                          portal_url TEXT NOT NULL DEFAULT '',
                          action TEXT NOT NULL,
                          summary TEXT NOT NULL,
                          target_username TEXT NOT NULL DEFAULT '',
                          details JSONB NOT NULL DEFAULT '{}'::jsonb
                        );
                        CREATE INDEX IF NOT EXISTS activity_log_created_at_idx ON activity_log (created_at DESC);
                        """
                    )
        _SCHEMA_READY = True
        _LAST_DB_ERROR = ""
        return True
    except Exception as exc:
        _LAST_DB_ERROR = _safe_db_error(exc)
        logger.warning("Could not prepare activity history database", exc_info=True)
        return False


def _require_schema():
    if ensure_schema():
        return
    detail = _LAST_DB_ERROR or "connection failed"
    raise RuntimeError(f"Activity history database is not available. {detail}")


def record_activity(
    *,
    action: str,
    summary: str,
    actor_username: str = "",
    actor_full_name: str = "",
    organization: str = "",
    portal_url: str = "",
    target_username: str = "",
    details: dict | None = None,
):
    """Persist one activity row. Never raises to callers."""
    try:
        if not ensure_schema():
            return False
        payload = details or {}
        with _connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO activity_log (
                      actor_username, actor_full_name, organization, portal_url,
                      action, summary, target_username, details
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb)
                    """,
                    (
                        actor_username or "",
                        actor_full_name or "",
                        organization or "",
                        portal_url or "",
                        action,
                        summary,
                        target_username or "",
                        json.dumps(payload),
                    ),
                )
        return True
    except Exception:
        logger.warning("Could not record activity: %s", action, exc_info=True)
        return False


def list_activity(limit: int = 100, offset: int = 0, action: str | None = None, actor_username: str | None = None):
    _require_schema()
    limit = max(1, min(int(limit or 100), 500))
    offset = max(0, int(offset or 0))
    clauses = []
    params: list = []
    if action:
        clauses.append("action = %s")
        params.append(action)
    if actor_username:
        clauses.append("LOWER(actor_username) = %s")
        params.append(actor_username.lower())
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with _connection() as conn:
        with conn.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) FROM activity_log {where}", params)
            total = int(cur.fetchone()[0])
            cur.execute(
                f"""
                SELECT id, created_at, actor_username, actor_full_name, organization,
                       portal_url, action, summary, target_username, details
                FROM activity_log
                {where}
                ORDER BY created_at DESC, id DESC
                LIMIT %s OFFSET %s
                """,
                [*params, limit, offset],
            )
            rows = cur.fetchall()
    events = []
    for row in rows:
        details = row[9] or {}
        if isinstance(details, str):
            try:
                details = json.loads(details)
            except Exception:
                details = {"raw": details}
        created = row[1]
        events.append(
            {
                "id": row[0],
                "created_at": created.isoformat() if hasattr(created, "isoformat") else str(created),
                "actor_username": row[2] or "",
                "actor_full_name": row[3] or "",
                "organization": row[4] or "",
                "portal_url": row[5] or "",
                "action": row[6] or "",
                "summary": row[7] or "",
                "target_username": row[8] or "",
                "details": details if isinstance(details, dict) else {},
            }
        )
    return {"events": events, "total": total, "limit": limit, "offset": offset}


def login_counts_last_week(actor_username: str | None = None):
    """Return how many times each user signed in during the last 7 days."""
    _require_schema()
    clauses = [
        "action = 'user_login'",
        "created_at >= NOW() - INTERVAL '7 days'",
        "COALESCE(actor_username, '') <> ''",
    ]
    params: list = []
    if actor_username:
        clauses.append("LOWER(actor_username) = %s")
        params.append(actor_username.lower())
    where = " AND ".join(clauses)
    with _connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT
                  LOWER(actor_username) AS username_key,
                  MAX(actor_username) AS actor_username,
                  MAX(NULLIF(actor_full_name, '')) AS actor_full_name,
                  COUNT(*) AS logins,
                  MAX(created_at) AS last_login_at
                FROM activity_log
                WHERE {where}
                GROUP BY LOWER(actor_username)
                ORDER BY logins DESC, actor_username ASC
                """,
                params,
            )
            rows = cur.fetchall()
    users = []
    for row in rows:
        last_login = row[4]
        users.append(
            {
                "username": row[1] or "",
                "full_name": row[2] or "",
                "logins": int(row[3] or 0),
                "last_login_at": last_login.isoformat() if hasattr(last_login, "isoformat") else str(last_login or ""),
            }
        )
    return {
        "days": 7,
        "total_logins": sum(item["logins"] for item in users),
        "users": users,
    }
