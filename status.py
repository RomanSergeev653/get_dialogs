#!/usr/bin/env python3
"""Статус выгрузки: сколько бесед в базе и прогресс сканирования."""

import os
import sys
from datetime import datetime, timezone

from dotenv import load_dotenv

from db import TalkDatabase


def format_eta(seconds: float) -> str:
    if seconds < 0 or seconds > 86400 * 30:
        return "—"
    hours, rem = divmod(int(seconds), 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}ч {minutes}м"
    if minutes:
        return f"{minutes}м {secs}с"
    return f"{secs}с"


def main() -> None:
    load_dotenv()
    load_dotenv("db.env")

    if not os.environ.get("DB_PASSWORD"):
        print("DB_PASSWORD не задан. Запустите: python setup_db.py")
        sys.exit(1)

    rate = float(os.environ.get("RATE", "7"))
    db = TalkDatabase()
    stats = db.get_stats()
    db.close()

    talks = stats["talks_in_db"]
    p = stats["progress"]

    print("=" * 50)
    print("Статус выгрузки amoCRM talks")
    print("=" * 50)
    print(f"  Бесед в базе:     {talks:,}")

    if not p or p["start_id"] is None:
        print("  Прогресс:         выгрузка ещё не запускалась")
        print("=" * 50)
        return

    start_id = p["start_id"]
    end_id = p["end_id"]
    total_range = end_id - start_id + 1 if end_id and start_id else 0
    scanned = p["scanned"] or 0
    remaining_ids = max(total_range - scanned, 0)

    print(f"  Диапазон ID:      {start_id:,} — {end_id:,} ({total_range:,} ID)")
    print(f"  Просканировано:   {scanned:,} / {total_range:,}")
    print(f"  Найдено (ok):     {p['ok_count']:,}")
    print(f"  Не найдено (404): {p['not_found_count']:,}")
    print(f"  Ошибки:           {p['error_count']:,}")
    print(f"  Последний ID:     {p['last_processed_id']}")
    print(f"  Следующий ID:     {p['next_id']}")

    if p["updated_at"]:
        print(f"  Обновлено:        {p['updated_at']}")

    if remaining_ids > 0 and scanned > 0 and p["updated_at"]:
        age = (datetime.now(timezone.utc) - p["updated_at"]).total_seconds()
        if age < 3600 and scanned >= 100:
            # грубая оценка по rate из env
            eta = remaining_ids / rate
            print(f"  ETA (~{rate} req/s): {format_eta(eta)}")
        elif remaining_ids > 0:
            eta = remaining_ids / rate
            print(f"  ETA (если ~{rate} req/s): {format_eta(eta)}")

    pct = (scanned / total_range * 100) if total_range else 0
    print(f"  Прогресс:         {pct:.1f}%")
    print("=" * 50)


if __name__ == "__main__":
    main()
