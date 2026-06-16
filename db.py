"""PostgreSQL: сохранение бесед и прогресса выгрузки."""

import logging
import os
from datetime import datetime, timezone
from typing import Any

import psycopg2
from psycopg2.extras import Json

UPSERT_TALK = """
INSERT INTO talks (
    talk_id, created_at, updated_at, created_at_dt, updated_at_dt,
    rate, contact_id, chat_id, entity_id, entity_type, status,
    is_in_work, is_read, origin, source_id, account_id,
    embedded_contact_id, embedded_lead_id, embedded_customer_id, raw
) VALUES (
    %(talk_id)s, %(created_at)s, %(updated_at)s, %(created_at_dt)s,
    %(updated_at_dt)s, %(rate)s, %(contact_id)s, %(chat_id)s,
    %(entity_id)s, %(entity_type)s, %(status)s, %(is_in_work)s,
    %(is_read)s, %(origin)s, %(source_id)s, %(account_id)s,
    %(embedded_contact_id)s, %(embedded_lead_id)s,
    %(embedded_customer_id)s, %(raw)s
)
ON CONFLICT (talk_id) DO UPDATE SET
    created_at = EXCLUDED.created_at,
    updated_at = EXCLUDED.updated_at,
    created_at_dt = EXCLUDED.created_at_dt,
    updated_at_dt = EXCLUDED.updated_at_dt,
    rate = EXCLUDED.rate,
    contact_id = EXCLUDED.contact_id,
    chat_id = EXCLUDED.chat_id,
    entity_id = EXCLUDED.entity_id,
    entity_type = EXCLUDED.entity_type,
    status = EXCLUDED.status,
    is_in_work = EXCLUDED.is_in_work,
    is_read = EXCLUDED.is_read,
    origin = EXCLUDED.origin,
    source_id = EXCLUDED.source_id,
    account_id = EXCLUDED.account_id,
    embedded_contact_id = EXCLUDED.embedded_contact_id,
    embedded_lead_id = EXCLUDED.embedded_lead_id,
    embedded_customer_id = EXCLUDED.embedded_customer_id,
    raw = EXCLUDED.raw,
    fetched_at = NOW()
"""

UPDATE_PROGRESS = """
UPDATE export_progress SET
    start_id = %(start_id)s,
    end_id = %(end_id)s,
    last_processed_id = %(last_processed_id)s,
    next_id = %(next_id)s,
    scanned = %(scanned)s,
    ok_count = %(ok_count)s,
    not_found_count = %(not_found_count)s,
    error_count = %(error_count)s,
    updated_at = %(updated_at)s
WHERE id = 1
"""


def _first_embedded_id(embedded: dict, key: str) -> int | None:
    items = embedded.get(key) or []
    if items and isinstance(items[0], dict) and items[0].get("id") is not None:
        return int(items[0]["id"])
    return None


def _unix_to_dt(value: int | None) -> datetime | None:
    if value is None:
        return None
    return datetime.fromtimestamp(value, tz=timezone.utc)


def _row_from_talk(data: dict) -> dict[str, Any]:
    embedded = data.get("_embedded") or {}
    created_at = data.get("created_at")
    updated_at = data.get("updated_at")
    return {
        "talk_id": data["talk_id"],
        "created_at": created_at,
        "updated_at": updated_at,
        "created_at_dt": _unix_to_dt(created_at),
        "updated_at_dt": _unix_to_dt(updated_at),
        "rate": data.get("rate"),
        "contact_id": data.get("contact_id"),
        "chat_id": data.get("chat_id"),
        "entity_id": data.get("entity_id"),
        "entity_type": data.get("entity_type"),
        "status": data.get("status"),
        "is_in_work": data.get("is_in_work"),
        "is_read": data.get("is_read"),
        "origin": data.get("origin"),
        "source_id": data.get("source_id"),
        "account_id": data.get("account_id"),
        "embedded_contact_id": _first_embedded_id(embedded, "contacts"),
        "embedded_lead_id": _first_embedded_id(embedded, "leads"),
        "embedded_customer_id": _first_embedded_id(embedded, "customers"),
        "raw": Json(data),
    }


class TalkDatabase:
    def __init__(self) -> None:
        self.conn = psycopg2.connect(
            host=os.environ.get("DB_HOST", "localhost"),
            port=os.environ.get("DB_PORT", "5432"),
            dbname=os.environ.get("DB_NAME", "amo_talks"),
            user=os.environ.get("DB_USER", "amo_talks"),
            password=os.environ.get("DB_PASSWORD", ""),
        )
        self.conn.autocommit = True
        logging.info(
            "PostgreSQL: %s@%s:%s/%s",
            os.environ.get("DB_USER", "amo_talks"),
            os.environ.get("DB_HOST", "localhost"),
            os.environ.get("DB_PORT", "5432"),
            os.environ.get("DB_NAME", "amo_talks"),
        )

    def upsert_talk(self, data: dict) -> None:
        with self.conn.cursor() as cur:
            cur.execute(UPSERT_TALK, _row_from_talk(data))

    def update_progress(
        self,
        start_id: int,
        end_id: int,
        last_processed_id: int,
        next_id: int | None,
        scanned: int,
        ok_count: int,
        not_found_count: int,
        error_count: int,
    ) -> None:
        with self.conn.cursor() as cur:
            cur.execute(
                UPDATE_PROGRESS,
                {
                    "start_id": start_id,
                    "end_id": end_id,
                    "last_processed_id": last_processed_id,
                    "next_id": next_id,
                    "scanned": scanned,
                    "ok_count": ok_count,
                    "not_found_count": not_found_count,
                    "error_count": error_count,
                    "updated_at": datetime.now(timezone.utc),
                },
            )

    def get_stats(self) -> dict:
        with self.conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM talks")
            talks_count = cur.fetchone()[0]
            cur.execute(
                """
                SELECT start_id, end_id, last_processed_id, next_id,
                       scanned, ok_count, not_found_count, error_count, updated_at
                FROM export_progress WHERE id = 1
                """
            )
            row = cur.fetchone()
        progress = None
        if row:
            progress = {
                "start_id": row[0],
                "end_id": row[1],
                "last_processed_id": row[2],
                "next_id": row[3],
                "scanned": row[4],
                "ok_count": row[5],
                "not_found_count": row[6],
                "error_count": row[7],
                "updated_at": row[8],
            }
        return {"talks_in_db": talks_count, "progress": progress}

    def close(self) -> None:
        self.conn.close()


def connect_db() -> TalkDatabase | None:
    if not os.environ.get("DB_PASSWORD"):
        return None
    return TalkDatabase()
