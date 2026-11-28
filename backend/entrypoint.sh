#!/bin/sh
# Production entrypoint: migrate, seed demo data, then start Gunicorn.
set -e

python manage.py migrate --noinput

# Idempotent demo seed. Never block startup if a seed step fails.
python manage.py seed_classes || true
python manage.py seed_data || true
python manage.py seed_assistant_demo || true

# Create or refresh the HOD account only when credentials are provided.
if [ -n "$DJANGO_HOD_EMAIL" ] && [ -n "$DJANGO_HOD_PASSWORD" ]; then
  python manage.py create_hod --update-password || true
fi

exec gunicorn odrms.wsgi:application \
  --bind "0.0.0.0:${PORT:-8000}" \
  --workers "${WEB_CONCURRENCY:-2}" \
  --timeout 120
