#!/usr/bin/env bash
# Запуск игры: ./run.sh          — веб-версия в браузере (порт 8000)
#            ./run.sh console    — обычная консольная игра
#            ./run.sh test       — самопроверка всех требований ТЗ
set -euo pipefail
cd "$(dirname "$0")"

python3 -c "import psycopg2" 2>/dev/null || python3 -m pip install -q -r requirements.txt

case "${1:-web}" in
  console|cli|term)
    exec python3 main.py "${@:2}"
    ;;
  test|selftest)
    exec python3 selftest.py
    ;;
  web|*)
    echo "Игра: http://localhost:${PORT:-8000}"
    exec python3 server.py
    ;;
esac
