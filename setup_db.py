#!/usr/bin/env python3
"""
Быстрая установка PostgreSQL через Docker Compose.
Создаёт db.env с учётными данными и запускает контейнер.
"""

import argparse
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB_ENV = ROOT / "db.env"
COMPOSE_FILE = ROOT / "docker-compose.yml"


def run(cmd: list[str], check: bool = True) -> subprocess.CompletedProcess:
    print(f"  $ {' '.join(cmd)}")
    return subprocess.run(cmd, check=check, cwd=ROOT)


def docker_available() -> bool:
    if not shutil.which("docker"):
        return False
    result = subprocess.run(
        ["docker", "info"],
        cwd=ROOT,
        capture_output=True,
    )
    return result.returncode == 0


def write_db_env(
    host: str,
    port: int,
    name: str,
    user: str,
    password: str,
) -> None:
    content = f"""# Сгенерировано setup_db.py — не коммитьте в git
DB_HOST={host}
DB_PORT={port}
DB_NAME={name}
DB_USER={user}
DB_PASSWORD={password}
"""
    DB_ENV.write_text(content, encoding="utf-8")
    print(f"\nУчётные данные записаны в: {DB_ENV}")


def print_connection(host: str, port: int, name: str, user: str, password: str) -> None:
    url = f"postgresql://{user}:{password}@{host}:{port}/{name}"
    print("\n" + "=" * 60)
    print("PostgreSQL готов. Данные для подключения:")
    print("=" * 60)
    print(f"  Host:     {host}")
    print(f"  Port:     {port}")
    print(f"  Database: {name}")
    print(f"  User:     {user}")
    print(f"  Password: {password}")
    print(f"  URL:      {url}")
    print("=" * 60)
    print("\nПроверка статуса выгрузки:")
    print("  python status.py")
    print("\nЗапуск выгрузки:")
    print("  python get_dialogs.py")
    print()


def wait_for_pg(user: str, name: str, timeout: int = 60) -> bool:
    for _ in range(timeout // 2):
        result = run(
            [
                "docker",
                "compose",
                "exec",
                "-T",
                "postgres",
                "pg_isready",
                "-U",
                user,
                "-d",
                name,
            ],
            check=False,
        )
        if result.returncode == 0:
            return True
        time.sleep(2)
    return False


def main() -> None:
    parser = argparse.ArgumentParser(description="Установка PostgreSQL для amo talks")
    parser.add_argument(
        "--host",
        default="localhost",
        help="Host для подключения снаружи (по умолчанию localhost)",
    )
    parser.add_argument("--port", type=int, default=5432, help="Порт PostgreSQL")
    parser.add_argument("--db-name", default="amo_talks", help="Имя базы")
    parser.add_argument("--db-user", default="amo_talks", help="Пользователь")
    parser.add_argument(
        "--password",
        default=None,
        help="Пароль (если не указан — генерируется случайный)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Пересоздать db.env даже если файл уже существует",
    )
    args = parser.parse_args()

    if not docker_available():
        print("Docker не найден или не запущен. Установите Docker и повторите.")
        sys.exit(1)

    if not COMPOSE_FILE.exists():
        print(f"Не найден {COMPOSE_FILE}")
        sys.exit(1)

    if DB_ENV.exists() and not args.force:
        print(f"{DB_ENV} уже существует. Используйте --force для пересоздания.")
        print("Или запустите: docker compose up -d")
        # Показать существующие данные
        for line in DB_ENV.read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.startswith("#"):
                print(f"  {line}")
        sys.exit(0)

    password = args.password or secrets.token_urlsafe(24)
    write_db_env(args.host, args.port, args.db_name, args.db_user, password)

    print("\nЗапуск PostgreSQL...")
    run(["docker", "compose", "--env-file", str(DB_ENV), "up", "-d"])

    print("Ожидание готовности PostgreSQL...")
    if not wait_for_pg(args.db_user, args.db_name):
        print("PostgreSQL не ответил вовремя. Проверьте: docker compose logs postgres")
        sys.exit(1)

    print_connection(args.host, args.port, args.db_name, args.db_user, password)


if __name__ == "__main__":
    main()
