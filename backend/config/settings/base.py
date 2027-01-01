"""Django settings. Every deployment-specific value comes from the environment (see .env.example)."""

from __future__ import annotations

import importlib.util
from datetime import timedelta
from pathlib import Path

from config.env import database_from_url, env_bool, env_int, env_json, env_list, env_str

BASE_DIR = Path(__file__).resolve().parent.parent.parent

DEBUG = env_bool("DJANGO_DEBUG", False)
SECRET_KEY = env_str("DJANGO_SECRET_KEY", "insecure-dev-only-key" if DEBUG else None)
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.admin",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",
    "drf_spectacular",
    "apps.core",
    "apps.accounts",
    "apps.audit",
    "apps.profiles",
    "apps.preferences",
    "apps.resumes",
    "apps.jobs",
    "apps.agents",
    "apps.applications",
    "apps.dashboard",
]

MIDDLEWARE = [
    "apps.core.middleware.RequestIdMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]

DATABASES = {"default": database_from_url(env_str("DATABASE_URL", f"sqlite:///{BASE_DIR / 'db.sqlite3'}"))}
if DATABASES["default"]["ENGINE"] == "django.db.backends.sqlite3":
    # Wait for the write lock instead of failing with "database is locked" when requests overlap.
    DATABASES["default"]["OPTIONS"] = {
        "timeout": 30,
        "transaction_mode": "IMMEDIATE",
        "init_command": "PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;",
    }
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "accounts.User"

# Argon2id when argon2-cffi is installed (production requirements); PBKDF2-SHA256 otherwise.
PASSWORD_HASHERS = [
    *(["django.contrib.auth.hashers.Argon2PasswordHasher"] if importlib.util.find_spec("argon2") is not None else []),
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
PASSWORD_RESET_TIMEOUT = 60 * 60  # seconds; also used for email verification links

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# Uploaded files are private. They are never served from MEDIA_URL; downloads go through
# an authenticated view (local storage) or short-lived presigned URLs (S3).
MEDIA_ROOT = Path(env_str("MEDIA_ROOT", str(BASE_DIR / "var" / "media")))
STORAGE_BACKEND = env_str("STORAGE_BACKEND", "local")
if STORAGE_BACKEND == "s3":
    _default_storage = {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "bucket_name": env_str("S3_BUCKET"),
            "endpoint_url": env_str("S3_ENDPOINT_URL", "") or None,
            "region_name": env_str("S3_REGION", "us-east-1"),
            "access_key": env_str("S3_ACCESS_KEY_ID", "") or None,
            "secret_key": env_str("S3_SECRET_ACCESS_KEY", "") or None,
            "default_acl": "private",
            "querystring_auth": True,
            "querystring_expire": 300,
            "file_overwrite": False,
            "object_parameters": {"ServerSideEncryption": "AES256"},
        },
    }
else:
    _default_storage = {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {"location": str(MEDIA_ROOT), "base_url": None},
    }
STORAGES = {
    "default": _default_storage,
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

RESUME_MAX_UPLOAD_BYTES = env_int("RESUME_MAX_UPLOAD_BYTES", 5 * 1024 * 1024)
# Page size for generated resumes when a request does not choose one: "A4" or "LETTER".
RESUME_DEFAULT_PAGE_SIZE = env_str("RESUME_DEFAULT_PAGE_SIZE", "A4").upper()
DATA_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = RESUME_MAX_UPLOAD_BYTES + 1024 * 1024

REDIS_URL = env_str("REDIS_URL", "")
if REDIS_URL:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": REDIS_URL}}
else:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

# Celery
CELERY_BROKER_URL = env_str("CELERY_BROKER_URL", REDIS_URL or "memory://")
CELERY_TASK_ALWAYS_EAGER = env_bool("CELERY_TASK_ALWAYS_EAGER", not REDIS_URL)
CELERY_TASK_EAGER_PROPAGATES = True
# Without a worker (eager mode), run slow jobs on a background thread so requests return at once.
BACKGROUND_THREAD = env_bool("BACKGROUND_THREAD", CELERY_TASK_ALWAYS_EAGER)
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_SOFT_TIME_LIMIT = 120
CELERY_TASK_TIME_LIMIT = 180
# Unrouted tasks (emails, exports, purges) go to "default", which the worker consumes.
CELERY_TASK_DEFAULT_QUEUE = "default"
CELERY_TASK_ROUTES = {
    # Exact names win over the patterns below: tailoring runs with the other agent work.
    "apps.resumes.tasks.run_resume_generation": {"queue": "agents"},
    "apps.resumes.tasks.*": {"queue": "extraction"},
    # Named explicitly: unrouted tasks go to Celery's built-in "celery" queue, which the Compose worker
    # (-Q default,extraction) does not consume. A dedicated "connectors" queue needs a worker change first.
    "apps.jobs.tasks.*": {"queue": "default"},
    "apps.agents.tasks.*": {"queue": "agents"},
    "apps.applications.tasks.*": {"queue": "agents"},
}
CELERY_BEAT_SCHEDULE = {
    "purge-deleted-resumes": {"task": "apps.resumes.tasks.purge_deleted_resumes", "schedule": 60 * 60 * 6},
    "recover-stuck-extractions": {"task": "apps.resumes.tasks.recover_stuck_extractions", "schedule": 60 * 5},
    "mark-stale-job-listings": {"task": "apps.jobs.tasks.mark_stale_listings", "schedule": 60 * 60 * 6},
    "sweep-agent-tasks": {"task": "apps.agents.tasks.sweep_agent_tasks", "schedule": 60},
    "recover-stale-preparations": {"task": "apps.applications.tasks.recover_stale_preparations", "schedule": 60},
    "revalidate-approvals": {"task": "apps.applications.tasks.revalidate_approvals", "schedule": 60 * 5},
}

# Job sources (see docs/integrations.md). The mock source serves fictional demo jobs only.
# Fictional demo jobs are off unless asked for, so results are real postings.
JOB_SOURCES_ENABLE_MOCK = env_bool("JOB_SOURCES_ENABLE_MOCK", False)
JOB_SOURCES_ENABLE_FEEDS = env_bool("JOB_SOURCES_ENABLE_FEEDS", True)  # Remotive, Jobicy, Adzuna
# MCP job-search servers (see connectors/job_sources/mcp.py). Tokens are only needed by some of them.
JOB_SOURCES_ENABLE_MCP = env_bool("JOB_SOURCES_ENABLE_MCP", False)
# Per-provider opt-in: review a provider's terms, then list its key. Nothing is enabled by default.
MCP_SOURCES = env_list("MCP_SOURCES", "")
MCP_TOOL_OVERRIDES = env_list("MCP_TOOL_OVERRIDES", "")  # "dice:search_jobs,theirstack:search_jobs"
JOB_SOURCES_MCP_TIMEOUT = float(env_int("JOB_SOURCES_MCP_TIMEOUT", 75))
MCP_MAX_RESULTS = env_int("MCP_MAX_RESULTS", 25)
MCP_TOKENS = {
    name: env_str(name, "") for name in ("APIFY_TOKEN", "LANDED_TOKEN", "STARTUP_JOBS_API_KEY", "THEIRSTACK_API_KEY")
}
# Free key from https://developer.adzuna.com/ adds jobs located in India (and other countries).
ADZUNA_APP_ID = env_str("ADZUNA_APP_ID", "")
ADZUNA_APP_KEY = env_str("ADZUNA_APP_KEY", "")
ADZUNA_COUNTRY = env_str("ADZUNA_COUNTRY", "in").lower()
JOB_SOURCES_HTTP_TIMEOUT = float(env_int("JOB_SOURCES_HTTP_TIMEOUT", 15))
JOB_SOURCES_USER_AGENT = env_str(
    "JOB_SOURCES_USER_AGENT", "CareerPilotBot/0.1 (+https://github.com/Ganesh2325/careerPilot)"
)

# LLM providers and agents (see docs/AGENT_ARCHITECTURE.md). The key is a secret: environment only, never
# committed, never logged. LLM_PROVIDER: "gemini" (needs GEMINI_API_KEY) or "mock"; empty picks gemini when a
# key is set, else mock. Default model names were taken from the google-gemini/cookbook "Choose a model"
# section on 2026-12-30 (ai.google.dev itself was not reachable from the build environment).
LLM_PROVIDER = env_str("LLM_PROVIDER", "")
GEMINI_API_KEY = env_str("GEMINI_API_KEY", "")
GEMINI_MODEL_FAST = env_str("GEMINI_MODEL_FAST", "gemini-3.5-flash-lite")
GEMINI_MODEL_STANDARD = env_str("GEMINI_MODEL_STANDARD", "gemini-helium")
LLM_TIMEOUT_S = env_int("LLM_TIMEOUT_S", 20)
# USD per million tokens, by model. gemini-helium and gemini-4-hydrogen prices are from the same cookbook page;
# gemini-3.5-flash-lite had no published price there, so it is not listed and its calls are costed at 0.
LLM_PRICING_USD_PER_MTOK = env_json(
    "LLM_PRICING_USD_PER_MTOK",
    {
        "gemini-helium": {"input": 1.5, "output": 7.5},
        "gemini-4-hydrogen": {"input": 1.5, "output": 7.5},
        "gemini-4-neon": {"input": 3.0, "output": 15.0},
    },
)
AGENT_MAX_CONCURRENCY = max(1, min(env_int("AGENT_MAX_CONCURRENCY", 8), 8))
# How long an approval of an application stays valid.
APPLICATION_APPROVAL_TTL_DAYS = max(1, env_int("APPLICATION_APPROVAL_TTL_DAYS", 7))
# How often a preparation whose worker stopped is started again before the application fails.
APPLICATION_PREPARATION_MAX_ATTEMPTS = max(1, env_int("APPLICATION_PREPARATION_MAX_ATTEMPTS", 3))
# Enables test-only management commands (browser tests). Never set it in a real deployment.
E2E_TESTING = env_bool("E2E_TESTING", False)
AGENT_SSE_WSGI_MAX_SECONDS = float(env_int("AGENT_SSE_WSGI_MAX_SECONDS", 55))

# Email
EMAIL_BACKEND = env_str("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
EMAIL_HOST = env_str("EMAIL_HOST", "localhost")
EMAIL_PORT = env_int("EMAIL_PORT", 25)
EMAIL_HOST_USER = env_str("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = env_str("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", False)
DEFAULT_FROM_EMAIL = env_str("DEFAULT_FROM_EMAIL", "CareerPilot <no-reply@localhost>")
FRONTEND_URL = env_str("FRONTEND_URL", "http://localhost:3000").rstrip("/")

# REST framework
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["apps.accounts.authentication.CareerPilotJWTAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_PAGINATION_CLASS": "apps.core.pagination.DefaultPagination",
    "PAGE_SIZE": 25,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.UserRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "user": env_str("THROTTLE_USER", "600/min"),
        "auth_login": env_str("THROTTLE_AUTH_LOGIN", "10/min"),
        "auth_register": env_str("THROTTLE_AUTH_REGISTER", "5/min"),
        "auth_email": env_str("THROTTLE_AUTH_EMAIL", "5/hour"),
        "auth_refresh": env_str("THROTTLE_AUTH_REFRESH", "30/min"),
        "upload": env_str("THROTTLE_UPLOAD", "20/hour"),
        "jobs_search": env_str("THROTTLE_JOBS_SEARCH", "30/hour"),
        "jobs_import": env_str("THROTTLE_JOBS_IMPORT", "60/hour"),
        "agent_chat": env_str("THROTTLE_AGENT_CHAT", "60/hour"),
        "resume_tailor": env_str("THROTTLE_RESUME_TAILOR", "60/hour"),
    },
    "EXCEPTION_HANDLER": "apps.core.exceptions.api_exception_handler",
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=env_int("JWT_ACCESS_MINUTES", 10)),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=env_int("JWT_REFRESH_DAYS", 7)),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "SIGNING_KEY": env_str("JWT_SIGNING_KEY", "") or SECRET_KEY,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "sub",
}
REFRESH_COOKIE_NAME = "cp_refresh"
REFRESH_COOKIE_PATH = "/api/v1/auth/"
REFRESH_COOKIE_SECURE = env_bool("REFRESH_COOKIE_SECURE", not DEBUG)
REFRESH_COOKIE_SAMESITE = "Lax"

SPECTACULAR_SETTINGS = {
    "TITLE": "CareerPilot API",
    "DESCRIPTION": "Versioned REST API for the CareerPilot job-search workspace.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "SCHEMA_PATH_PREFIX": "/api/v1",
}

CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS", FRONTEND_URL)
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOW_HEADERS = ["accept", "authorization", "content-type", "x-request-id", "x-csrf-protection"]
CSRF_TRUSTED_ORIGINS = CORS_ALLOWED_ORIGINS

SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
SECURE_REFERRER_POLICY = "same-origin"
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
if not DEBUG:
    SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", True)
    SECURE_HSTS_SECONDS = env_int("SECURE_HSTS_SECONDS", 31536000)
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "request_id": {"()": "apps.core.logging.RequestIdFilter"},
        "redact": {"()": "apps.core.logging.RedactingFilter"},
    },
    "formatters": {"json": {"()": "apps.core.logging.JsonFormatter"}},
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "json", "filters": ["request_id", "redact"]}
    },
    "root": {"handlers": ["console"], "level": env_str("LOG_LEVEL", "INFO")},
    "loggers": {"django.request": {"level": "WARNING"}},
}

SENTRY_DSN = env_str("SENTRY_DSN", "")
ADMIN_URL = env_str("DJANGO_ADMIN_URL", "admin/")
