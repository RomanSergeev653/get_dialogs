#!/usr/bin/env bash
# Быстрая установка PostgreSQL (Linux/macOS)
set -euo pipefail
cd "$(dirname "$0")"

echo "=== Установка зависимостей Python ==="
python3 -m pip install -r requirements.txt

echo ""
echo "=== Установка PostgreSQL (Docker) ==="
python3 setup_db.py "$@"
