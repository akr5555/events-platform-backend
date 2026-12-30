from datetime import timedelta

import pytest
from django.contrib.auth.models import User
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Profile, Role

PASSWORD = "s3cure-Passw0rd"


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def make_user(db):
    def make(email, role=Role.SEEKER, verified=True):
        user = User.objects.create_user(email, email, PASSWORD)
        Profile.objects.create(
            user=user,
            role=role,
            email_verified_at=timezone.now() if verified else None,
        )
        return user

    return make


@pytest.fixture
def client_for():
    def make(user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    return make


@pytest.fixture
def seeker(make_user):
    return make_user("seeker@example.com")


@pytest.fixture
def facilitator(make_user):
    return make_user("facilitator@example.com", Role.FACILITATOR)


@pytest.fixture
def hours():
    """hours(2) is two hours from now, hours(-2) two hours ago."""
    return lambda n: timezone.now() + timedelta(hours=n)
