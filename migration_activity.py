"""Recent item, group, and add-on changes from the migration database."""

from __future__ import annotations

import os
from pathlib import Path

DEFAULT_MIGRATION_DATABASE_URL = "postgresql://migration:migration@127.0.0.1:5434/migration"

_ACTIVITY_SQL = """
with events as (
  select lower(owner_username) as username, 'items' as kind, modified_at as at
  from items
  where modified_at >= now() - make_interval(days => %(days)s)
    and coalesce(owner_username, '') <> ''
    and (%(org_ids)s::uuid[] is null or org_id = any(%(org_ids)s::uuid[]))

  union all
  select lower(owner_username), 'groups', modified_at
  from groups
  where modified_at >= now() - make_interval(days => %(days)s)
    and coalesce(owner_username, '') <> ''
    and (%(org_ids)s::uuid[] is null or org_id = any(%(org_ids)s::uuid[]))

  union all
  select lower(coalesce(
           i.owner_username,
           case when jsonb_typeof(h.new_value) = 'object' then h.new_value->>'owner' end,
           case when jsonb_typeof(h.old_value) = 'object' then h.old_value->>'owner' end
         )),
         'items',
         h.detected_at
  from change_history h
  left join items i on i.org_id = h.org_id and i.item_id = h.entity_id
  where h.entity_type = 'item'
    and h.detected_at >= now() - make_interval(days => %(days)s)
    and (%(org_ids)s::uuid[] is null or h.org_id = any(%(org_ids)s::uuid[]))

  union all
  select lower(coalesce(
           g.owner_username,
           case when jsonb_typeof(h.new_value) = 'object' then h.new_value->>'owner' end,
           case when jsonb_typeof(h.old_value) = 'object' then h.old_value->>'owner' end
         )),
         'groups',
         h.detected_at
  from change_history h
  left join groups g on g.org_id = h.org_id and g.group_id = h.entity_id
  where h.entity_type = 'group'
    and h.detected_at >= now() - make_interval(days => %(days)s)
    and (%(org_ids)s::uuid[] is null or h.org_id = any(%(org_ids)s::uuid[]))

  union all
  select lower(coalesce(nullif(h.details_json->>'subject', ''), split_part(h.entity_id, ':', 2))),
         'groups',
         h.detected_at
  from change_history h
  where h.entity_type = 'group_member'
    and h.detected_at >= now() - make_interval(days => %(days)s)
    and (%(org_ids)s::uuid[] is null or h.org_id = any(%(org_ids)s::uuid[]))

  union all
  select lower(coalesce(
           i.owner_username,
           nullif(h.details_json->>'subject', '')
         )),
         'items',
         h.detected_at
  from change_history h
  left join items i
    on i.org_id = h.org_id and i.item_id = split_part(h.entity_id, ':', 2)
  where h.entity_type = 'group_share'
    and h.detected_at >= now() - make_interval(days => %(days)s)
    and (%(org_ids)s::uuid[] is null or h.org_id = any(%(org_ids)s::uuid[]))

  union all
  select lower(username), 'add-ons', found_at
  from license_changes
  where found_at >= now() - make_interval(days => %(days)s)
    and coalesce(username, '') <> ''
    and lower(kind) not in ('user', 'user type', 'role', 'status')
    and (%(org_ids)s::uuid[] is null or org_id = any(%(org_ids)s::uuid[]))
)
select username,
       count(*)::int as changes,
       max(at) as last_change_at,
       array_remove(array_agg(distinct kind), null) as kinds
from events
where coalesce(username, '') <> ''
group by username
"""


def _load_env_file():
    env_path = Path(__file__).with_name(".env")
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def migration_database_url():
    _load_env_file()
    return (os.environ.get("MIGRATION_DATABASE_URL") or DEFAULT_MIGRATION_DATABASE_URL).strip()


def _portal_key(url):
    value = (url or "").strip().rstrip("/").lower()
    if value.endswith("/home"):
        value = value[:-5].rstrip("/")
    if value.endswith("/portal"):
        value = value[:-7].rstrip("/")
    return value


def recent_change_activity(portal_url, days=7):
    """Usernames with item, group, or add-on changes in the last `days` days."""
    import psycopg

    days = max(1, min(int(days or 7), 90))
    with psycopg.connect(migration_database_url(), connect_timeout=3) as conn:
        with conn.cursor() as cur:
            cur.execute("select org_id, url from organizations")
            rows = cur.fetchall()
            wanted = _portal_key(portal_url)
            org_ids = [row[0] for row in rows if wanted and _portal_key(row[1]) == wanted]
            cur.execute(_ACTIVITY_SQL, {"days": days, "org_ids": org_ids or None})
            found = cur.fetchall()
    people = {}
    for username, changes, last_change, kinds in found:
        moment = last_change.isoformat() if hasattr(last_change, "isoformat") else str(last_change or "")
        people[username] = {
            "username": username,
            "changes": int(changes or 0),
            "last_change_at": moment,
            "kinds": sorted(kinds or []),
        }
    return {
        "days": days,
        "matched_portal": bool(org_ids),
        "users": people,
    }
