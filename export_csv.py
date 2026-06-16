#!/usr/bin/env python3
"""Экспорт бесед из PostgreSQL в CSV."""

import argparse
import csv
import json
import os
import sys
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

FLAT_COLUMNS = [
    "talk_id",
    "created_at",
    "updated_at",
    "created_at_dt",
    "updated_at_dt",
    "rate",
    "contact_id",
    "chat_id",
    "entity_id",
    "entity_type",
    "status",
    "is_in_work",
    "is_read",
    "origin",
    "source_id",
    "account_id",
    "embedded_contact_id",
    "embedded_lead_id",
    "embedded_customer_id",
    "fetched_at",
]


def main() -> None:
    load_dotenv()
    load_dotenv("db.env")

    parser = argparse.ArgumentParser(description="Экспорт talks в CSV")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default="talks_export.csv",
        help="Путь к CSV-файлу (по умолчанию talks_export.csv)",
    )
    parser.add_argument(
        "--with-raw",
        action="store_true",
        help="Добавить колонку raw (полный JSON)",
    )
    parser.add_argument(
        "--delimiter",
        default=";",
        help="Разделитель CSV (по умолчанию ; для Excel в России)",
    )
    args = parser.parse_args()

    if not os.environ.get("DB_PASSWORD"):
        print("DB_PASSWORD не задан. Запустите: python setup_db.py")
        sys.exit(1)

    columns = list(FLAT_COLUMNS)
    if args.with_raw:
        columns.append("raw")

    source = "talks_flat" if not args.with_raw else "talks"
    col_list = ", ".join(columns)
    if args.with_raw:
        col_list = ", ".join(FLAT_COLUMNS) + ", raw::text AS raw"

    conn = psycopg2.connect(
        host=os.environ.get("DB_HOST", "localhost"),
        port=os.environ.get("DB_PORT", "5432"),
        dbname=os.environ.get("DB_NAME", "amo_talks"),
        user=os.environ.get("DB_USER", "amo_talks"),
        password=os.environ.get("DB_PASSWORD", ""),
    )

    with conn.cursor(name="csv_export") as cur:
        cur.itersize = 5000
        cur.execute(f"SELECT {col_list} FROM {source} ORDER BY talk_id")

        with args.output.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f, delimiter=args.delimiter)
            writer.writerow(columns)

            count = 0
            for row in cur:
                out = list(row)
                if args.with_raw and out[-1] is not None:
                    # JSON в одну строку для CSV
                    out[-1] = json.dumps(json.loads(out[-1]), ensure_ascii=False)
                writer.writerow(out)
                count += 1
                if count % 50000 == 0:
                    print(f"  ... {count:,} строк")

    conn.close()
    print(f"Экспортировано {count:,} строк → {args.output}")


if __name__ == "__main__":
    main()
