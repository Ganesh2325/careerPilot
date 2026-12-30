# Backend image: API (uvicorn), Celery worker, and Celery beat all run from this image.
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
COPY backend/requirements/ requirements/
RUN pip install -r requirements/production.txt

COPY backend/ .
RUN useradd --system --uid 10001 --home /app careerpilot \
    && mkdir -p /app/var/media /app/staticfiles \
    && chown -R careerpilot /app/var /app/staticfiles
USER careerpilot

EXPOSE 8000
CMD ["uvicorn", "config.asgi:application", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
