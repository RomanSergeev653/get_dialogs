#!/usr/bin/env python3
"""
Выгрузка бесед amoCRM через GET /api/v4/talks/{id}.

Скорость запросов ограничена (по умолчанию 7 req/s — лимит одного виджета).
Прогресс сохраняется в state.json и PostgreSQL — скрипт можно остановить
и продолжить позже.
"""

import argparse
import json
import logging
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

from db import connect_db

DEFAULT_RATE = 7.0
DEFAULT_OUTPUT = "talks.jsonl"
DEFAULT_STATE = "state.json"
DEFAULT_ERRORS = "errors.jsonl"


def setup_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


class RateLimiter:
    """Ограничение: не более max_per_second запросов."""

    def __init__(self, max_per_second: float) -> None:
        self._interval = 1.0 / max_per_second
        self._last = 0.0

    def wait(self) -> None:
        now = time.monotonic()
        elapsed = now - self._last
        if elapsed < self._interval:
            time.sleep(self._interval - elapsed)
        self._last = time.monotonic()


class AmoTalkFetcher:
    def __init__(
        self,
        domain: str,
        token: str,
        rate_limiter: RateLimiter,
        max_retries: int = 5,
    ) -> None:
        self.base_url = f"https://{domain}/api/v4/talks"
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {token}",
                "Accept": "application/hal+json",
            }
        )
        self.rate_limiter = rate_limiter
        self.max_retries = max_retries

    def fetch(self, talk_id: int) -> tuple[str, dict | None]:
        """
        Возвращает (status, data).
        status: 'ok' | 'not_found' | 'error'
        """
        url = f"{self.base_url}/{talk_id}"

        for attempt in range(self.max_retries):
            self.rate_limiter.wait()
            try:
                resp = self.session.get(url, timeout=60)
            except requests.RequestException as exc:
                wait = min(2 ** attempt, 60)
                logging.warning(
                    "talk_id=%s сеть: %s — повтор через %ss (попытка %d/%d)",
                    talk_id,
                    exc,
                    wait,
                    attempt + 1,
                    self.max_retries,
                )
                time.sleep(wait)
                continue

            if resp.status_code == 200:
                return "ok", resp.json()

            if resp.status_code == 404:
                return "not_found", None

            if resp.status_code == 401:
                logging.error("401 Unauthorized — проверьте AMO_TOKEN")
                sys.exit(1)

            if resp.status_code == 402:
                logging.error("402 — аккаунт не оплачен")
                sys.exit(1)

            if resp.status_code in (429, 502, 503, 504):
                wait = min(2 ** attempt * 5, 120)
                logging.warning(
                    "talk_id=%s HTTP %d — пауза %ss (попытка %d/%d)",
                    talk_id,
                    resp.status_code,
                    wait,
                    attempt + 1,
                    self.max_retries,
                )
                time.sleep(wait)
                continue

            if resp.status_code == 403:
                logging.warning("talk_id=%s HTTP 403 — недостаточно прав", talk_id)
                return "error", {"talk_id": talk_id, "status_code": 403}

            logging.warning(
                "talk_id=%s HTTP %d: %s",
                talk_id,
                resp.status_code,
                resp.text[:200],
            )
            return "error", {
                "talk_id": talk_id,
                "status_code": resp.status_code,
                "body": resp.text[:500],
            }

        return "error", {"talk_id": talk_id, "error": "max_retries_exceeded"}


def load_state(path: Path) -> dict:
    if path.exists():
        with path.open(encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_state(path: Path, state: dict) -> None:
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    tmp.replace(path)


def load_ids_from_file(path: Path) -> list[int]:
    ids: list[int] = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            ids.append(int(line.split()[0]))
    return ids


def iter_talk_ids(
    start_id: int,
    end_id: int,
    ids_file: Path | None,
    resume_from: int | None,
) -> list[int]:
    if ids_file:
        ids = load_ids_from_file(ids_file)
        if resume_from is not None:
            ids = [i for i in ids if i >= resume_from]
        return ids

    actual_start = resume_from if resume_from is not None else start_id
    if actual_start > end_id:
        return []
    return list(range(actual_start, end_id + 1))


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


def env_int(name: str, default: int | None = None) -> int | None:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    return int(raw)


def env_float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    return float(raw)


def main() -> None:
    load_dotenv()
    load_dotenv("db.env")

    parser = argparse.ArgumentParser(
        description="Выгрузка бесед amoCRM (GET /api/v4/talks/{id})"
    )
    parser.add_argument(
        "--start-id",
        type=int,
        default=None,
        help="Начальный talk_id (или START_ID в .env)",
    )
    parser.add_argument(
        "--end-id",
        type=int,
        default=None,
        help="Конечный talk_id (или END_ID в .env)",
    )
    parser.add_argument(
        "--ids-file",
        type=Path,
        default=None,
        help="Файл со списком talk_id (один ID на строку)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"Файл результата (JSONL), по умолчанию {DEFAULT_OUTPUT}",
    )
    parser.add_argument(
        "--state",
        type=Path,
        default=DEFAULT_STATE,
        help=f"Файл состояния для resume, по умолчанию {DEFAULT_STATE}",
    )
    parser.add_argument(
        "--errors",
        type=Path,
        default=DEFAULT_ERRORS,
        help=f"Лог ошибок (JSONL), по умолчанию {DEFAULT_ERRORS}",
    )
    parser.add_argument(
        "--rate",
        type=float,
        default=None,
        help=f"Макс. запросов в секунду (или RATE в .env, по умолчанию {DEFAULT_RATE})",
    )
    parser.add_argument(
        "--checkpoint",
        type=int,
        default=100,
        help="Сохранять state каждые N обработанных ID",
    )
    parser.add_argument(
        "--no-resume",
        action="store_true",
        help="Не продолжать с сохранённого прогресса",
    )
    parser.add_argument(
        "--no-jsonl",
        action="store_true",
        help="Не писать talks.jsonl (только PostgreSQL)",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Подробный лог",
    )
    args = parser.parse_args()

    setup_logging(args.verbose)

    domain = os.environ.get("AMO_DOMAIN", "").strip()
    token = os.environ.get("AMO_TOKEN", "").strip()

    if not domain or not token:
        logging.error(
            "Задайте AMO_DOMAIN и AMO_TOKEN в .env или переменных окружения"
        )
        sys.exit(1)

    start_id = args.start_id if args.start_id is not None else env_int("START_ID", 1)
    end_id = args.end_id if args.end_id is not None else env_int("END_ID")
    rate = args.rate if args.rate is not None else env_float("RATE", DEFAULT_RATE)

    if not args.ids_file and end_id is None:
        logging.error("Укажите END_ID в .env или --end-id (или --ids-file)")
        sys.exit(1)

    database = connect_db()
    if database is None:
        logging.warning(
            "PostgreSQL не настроен (нет DB_PASSWORD). "
            "Запустите: python setup_db.py"
        )

    state = load_state(args.state) if not args.no_resume else {}
    resume_from: int | None = None

    if state and not args.no_resume:
        resume_from = state.get("next_id")
        logging.info(
            "Продолжаем с talk_id=%s (ранее: ok=%d, 404=%d, err=%d)",
            resume_from,
            state.get("ok", 0),
            state.get("not_found", 0),
            state.get("errors", 0),
        )

    talk_ids = iter_talk_ids(
        start_id,
        end_id or 0,
        args.ids_file,
        resume_from,
    )

    total = len(talk_ids)
    if total == 0:
        logging.info("Нечего обрабатывать — выгрузка завершена")
        if database:
            database.close()
        return

    logging.info(
        "Домен: %s | ID: %s—%s (%d) | rate: %.1f req/s | ETA ~%s",
        domain,
        talk_ids[0],
        talk_ids[-1],
        total,
        rate,
        format_eta(total / rate),
    )

    fetcher = AmoTalkFetcher(domain, token, RateLimiter(rate))

    counts = {
        "ok": state.get("ok", 0),
        "not_found": state.get("not_found", 0),
        "errors": state.get("errors", 0),
    }
    scanned_base = 0
    if resume_from is not None and not args.ids_file and end_id is not None:
        scanned_base = resume_from - start_id

    started = time.monotonic()
    processed = 0
    write_jsonl = not args.no_jsonl

    output_exists = args.output.exists() if write_jsonl else False

    out_ctx = (
        args.output.open("a", encoding="utf-8") if write_jsonl else None
    )
    err_ctx = args.errors.open("a", encoding="utf-8")

    try:
        with err_ctx as err_f:
            out_f = out_ctx
            for idx, talk_id in enumerate(talk_ids):
                status, data = fetcher.fetch(talk_id)
                processed += 1

                if status == "ok" and data is not None:
                    if out_f is not None:
                        out_f.write(json.dumps(data, ensure_ascii=False) + "\n")
                        out_f.flush()
                    if database:
                        database.upsert_talk(data)
                    counts["ok"] += 1
                elif status == "not_found":
                    counts["not_found"] += 1
                else:
                    err_f.write(
                        json.dumps(
                            {"talk_id": talk_id, "result": data},
                            ensure_ascii=False,
                        )
                        + "\n"
                    )
                    err_f.flush()
                    counts["errors"] += 1

                if processed % args.checkpoint == 0 or processed == total:
                    if args.ids_file:
                        next_id = (
                            talk_ids[idx + 1] if idx + 1 < len(talk_ids) else None
                        )
                    else:
                        next_id = talk_id + 1

                    save_state(
                        args.state,
                        {
                            "next_id": next_id,
                            "last_processed_id": talk_id,
                            "ok": counts["ok"],
                            "not_found": counts["not_found"],
                            "errors": counts["errors"],
                            "updated_at": datetime.now(timezone.utc).isoformat(),
                            "domain": domain,
                            "output": str(args.output),
                        },
                    )

                    if database and end_id is not None:
                        database.update_progress(
                            start_id=start_id,
                            end_id=end_id,
                            last_processed_id=talk_id,
                            next_id=next_id,
                            scanned=scanned_base + processed,
                            ok_count=counts["ok"],
                            not_found_count=counts["not_found"],
                            error_count=counts["errors"],
                        )

                if processed % 500 == 0 or processed == total:
                    elapsed = time.monotonic() - started
                    rate_actual = processed / elapsed if elapsed > 0 else 0
                    remaining = total - processed
                    eta = remaining / rate_actual if rate_actual > 0 else 0
                    logging.info(
                        "прогресс %d/%d | ok=%d 404=%d err=%d | %.2f req/s | ETA %s",
                        processed,
                        total,
                        counts["ok"],
                        counts["not_found"],
                        counts["errors"],
                        rate_actual,
                        format_eta(eta),
                    )
    finally:
        if out_ctx is not None:
            out_ctx.close()
        if database:
            database.close()

    elapsed = time.monotonic() - started
    logging.info(
        "Готово за %s | ok=%d | 404=%d | err=%d",
        format_eta(elapsed),
        counts["ok"],
        counts["not_found"],
        counts["errors"],
    )

    if write_jsonl:
        logging.info("Файл: %s", args.output)
    if database:
        logging.info("База: %d бесед (python status.py)", counts["ok"])

    if write_jsonl and not output_exists and counts["ok"] == 0:
        logging.warning("Ни одной беседы не найдено — проверьте диапазон ID")


if __name__ == "__main__":
    main()
