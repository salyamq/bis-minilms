#!/bin/sh
# Local startup with an isolated PostgreSQL cluster inside the project.
set -eu
cd "$(dirname "$0")"

if ! command -v pg_ctl >/dev/null 2>&1 || ! command -v initdb >/dev/null 2>&1; then
  echo "PostgreSQL 14+ is required. On macOS: brew install postgresql@18"
  echo "Alternatively, use Docker as described in README.md."
  exit 1
fi
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
fi
.venv/bin/python -m pip install -r requirements.txt --disable-pip-version-check

export POSTGRES_DB=mini_lms POSTGRES_USER=mini_lms POSTGRES_PASSWORD=mini_lms_local
export POSTGRES_HOST=127.0.0.1 POSTGRES_PORT=55432
export PGHOST="$POSTGRES_HOST" PGPORT="$POSTGRES_PORT" PGUSER="$POSTGRES_USER" PGPASSWORD="$POSTGRES_PASSWORD"
TASK_DB="$PWD/.postgres"
if [ ! -f "$TASK_DB/data/PG_VERSION" ]; then
  mkdir -p "$TASK_DB/socket"
  # Trust is limited to this development cluster on loopback and its private socket.
  initdb -D "$TASK_DB/data" -U mini_lms -A trust --encoding=UTF8 --locale=C >/dev/null
fi
mkdir -p "$TASK_DB/socket"
if ! pg_ctl -D "$TASK_DB/data" status >/dev/null 2>&1; then
  pg_ctl -D "$TASK_DB/data" -l "$TASK_DB/server.log" -o "-h 127.0.0.1 -p 55432 -k '$TASK_DB/socket'" start
fi
if [ "$(psql -d postgres -Atqc "SELECT 1 FROM pg_database WHERE datname = 'mini_lms'")" != "1" ]; then
  createdb mini_lms
fi
.venv/bin/python manage.py migrate --noinput
.venv/bin/python manage.py seed_demo
.venv/bin/python manage.py seed_room_demo
echo "MiniLMS: http://127.0.0.1:8000 | teacher / demo12345 | student / demo12345"
exec .venv/bin/python manage.py runserver 127.0.0.1:8000
