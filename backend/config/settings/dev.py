"""Local development defaults. Values can still be overridden from the environment."""

import os

os.environ.setdefault("DJANGO_DEBUG", "true")

from config.settings.base import *  # noqa: F403
