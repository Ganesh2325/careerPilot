"""Settings for the automated test suite. External services are replaced with in-process fakes."""

import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test-secret-key-not-for-production")
os.environ.setdefault("DATABASE_URL", "sqlite://:memory:")

from config.settings.base import *  # noqa: F403
from config.settings.base import BASE_DIR, REST_FRAMEWORK

DEBUG = False
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]  # speed only; never in production
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
CELERY_TASK_ALWAYS_EAGER = True
BACKGROUND_THREAD = False
CELERY_BROKER_URL = "memory://"
MEDIA_ROOT = BASE_DIR / "var" / "test-media"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage", "OPTIONS": {"location": str(MEDIA_ROOT)}},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
SECURE_SSL_REDIRECT = False
REFRESH_COOKIE_SECURE = True
FRONTEND_URL = "http://testserver-frontend"
REST_FRAMEWORK = {
    **REST_FRAMEWORK,
    "DEFAULT_THROTTLE_RATES": {
        **REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"],
        "auth_login": "1000/min",
        "auth_register": "1000/min",
        "auth_email": "1000/min",
        "upload": "1000/min",
        "jobs_search": "1000/min",
        "jobs_import": "1000/min",
        "agent_chat": "1000/min",
        "resume_tailor": "1000/min",
    },
}
JOB_SOURCES_ENABLE_MOCK = True
JOB_SOURCES_ENABLE_FEEDS = False  # no test touches the network
JOB_SOURCES_ENABLE_MCP = False
ADZUNA_APP_ID = ""
ADZUNA_APP_KEY = ""
# No test ever calls a real LLM: the mock provider, or fakes installed by the tests.
LLM_PROVIDER = "mock"
GEMINI_API_KEY = ""
AGENT_SSE_WSGI_MAX_SECONDS = 5.0
LOGGING = {"version": 1, "disable_existing_loggers": False}
