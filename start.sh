#!/bin/sh
set -e

python manage.py migrate --noinput

# Hosts without background workers can run the email scheduler in here.
if [ "$RUN_SCHEDULER" = "true" ]; then
    python manage.py send_scheduled_emails --loop 60 &
fi

# One process with threads: the rate limiter counts in process memory.
exec gunicorn config.wsgi --bind "0.0.0.0:${PORT:-8000}" --workers 1 --threads 8 --access-logfile -
