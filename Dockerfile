FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && groupadd --system app \
    && useradd --system --gid app app

COPY --chown=app:app manage.py ./
COPY --chown=app:app config/ config/
COPY --chown=app:app events/ events/
RUN DJANGO_DEBUG=0 DJANGO_ALLOWED_HOSTS=build.invalid FRONTEND_URL=https://build.invalid \
    DJANGO_SECRET_KEY=build-only-secret-key-for-collecting-static-files-not-used-at-runtime \
    python manage.py collectstatic --noinput
USER app

CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "2"]
