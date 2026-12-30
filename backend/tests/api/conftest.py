from __future__ import annotations

import shutil
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from django.conf import settings
from django.core import mail
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.authentication import issue_tokens
from apps.accounts.models import ConsentPurpose, ConsentRecord, User

PASSWORD = "Correct-Horse-42-battery"


@pytest.fixture(autouse=True)
def _db(transactional_db: Any) -> None:
    """Real commits, so transaction.on_commit hooks (emails, Celery tasks) run as in production."""


@pytest.fixture(autouse=True)
def _clean_media() -> Iterator[None]:
    yield
    shutil.rmtree(settings.MEDIA_ROOT, ignore_errors=True)


@pytest.fixture(autouse=True)
def _clear_outbox() -> None:
    mail.outbox.clear()


@pytest.fixture
def anon() -> APIClient:
    return APIClient()


@pytest.fixture
def make_user() -> Callable[..., User]:
    counter = iter(range(1000))

    def make(*, verified: bool = True, consents: tuple[str, ...] = tuple(ConsentPurpose.values), **extra: Any) -> User:
        n = next(counter)
        user = User.objects.create_user(
            email=extra.pop("email", f"user{n}@example.com"),
            password=PASSWORD,
            full_name=extra.pop("full_name", f"Test User {n}"),
            email_verified_at=timezone.now() if verified else None,
            **extra,
        )
        for purpose in consents:
            ConsentRecord.objects.create(user=user, purpose=purpose, notice_version="test")
        return user

    return make


def client_for(user: User) -> APIClient:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {issue_tokens(user).access_token}")
    return client


@pytest.fixture
def user(make_user: Callable[..., User]) -> User:
    return make_user()


@pytest.fixture
def client(user: User) -> APIClient:
    return client_for(user)


@pytest.fixture
def other_client(make_user: Callable[..., User]) -> APIClient:
    return client_for(make_user())
