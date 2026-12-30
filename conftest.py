from datetime import timedelta

import pytest
from django.contrib.auth.models import User
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Profile, Role
from events.models import Event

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


@pytest.fixture
def make_event(facilitator, hours):
    def make(**fields):
        starts_at = fields.pop("starts_at", hours(24))
        return Event.objects.create(
            **{
                "title": "Breathwork",
                "description": "A calm session",
                "language": "English",
                "location": "Berlin",
                "starts_at": starts_at,
                "ends_at": starts_at + timedelta(hours=1),
                "created_by": facilitator,
                **fields,
            }
        )

    return make


@pytest.fixture
def assert_error():
    def check(response, status, code):
        assert response.status_code == status, response.data
        assert set(response.data) == {"detail", "code"}
        assert isinstance(response.data["detail"], str)
        assert response.data["code"] == code

    return check
