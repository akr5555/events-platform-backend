import re
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.utils import timezone
from rest_framework.throttling import ScopedRateThrottle

from accounts.models import EmailOTP
from conftest import PASSWORD

pytestmark = pytest.mark.django_db

EMAIL = "new@example.com"
SIGNUP = {"email": EMAIL, "password": PASSWORD, "role": "seeker"}


def sent_code(mailoutbox):
    return re.search(r"\b\d{6}\b", mailoutbox[-1].body).group()


def wrong_code(code):
    return f"{(int(code) + 1) % 1_000_000:06d}"


def end_cooldown():
    EmailOTP.objects.update(sent_at=timezone.now() - timedelta(hours=1))


def test_signup_verify_login_refresh_flow(api, mailoutbox, assert_error):
    response = api.post("/auth/signup", SIGNUP, format="json")
    assert response.status_code == 201
    assert "password" not in response.data
    assert mailoutbox[0].to == [EMAIL]
    code = sent_code(mailoutbox)
    assert code not in EmailOTP.objects.get().code_hash

    credentials = {"email": EMAIL, "password": PASSWORD}
    response = api.post("/auth/login", credentials, format="json")
    assert_error(response, 403, "email_not_verified")

    response = api.post(
        "/auth/verify-email", {"email": EMAIL, "otp": code}, format="json"
    )
    assert response.status_code == 200

    tokens = api.post("/auth/login", credentials, format="json").data
    assert set(tokens) == {"access", "refresh"}

    rotated = api.post("/auth/refresh", {"refresh": tokens["refresh"]}, format="json")
    assert rotated.status_code == 200
    assert rotated.data["refresh"] != tokens["refresh"]
    reused = api.post("/auth/refresh", {"refresh": tokens["refresh"]}, format="json")
    assert_error(reused, 401, "token_not_valid")


def test_signup_accepts_role_as_written_in_the_brief(api):
    response = api.post(
        "/auth/signup", {**SIGNUP, "role": "Facilitator"}, format="json"
    )
    assert response.status_code == 201
    assert User.objects.get().profile.role == "facilitator"


@pytest.mark.parametrize(
    "change",
    [
        {"username": "bob"},
        {"role": "admin"},
        {"role": None},
        {"email": "nope"},
        {"password": "12345678"},
        {"password": EMAIL},
    ],
)
def test_signup_rejects_bad_input(api, change, assert_error):
    response = api.post("/auth/signup", {**SIGNUP, **change}, format="json")
    assert_error(response, 400, "validation_error")
    assert not User.objects.exists()


@pytest.mark.parametrize("body", [[], "text", 5])
def test_non_object_bodies_are_rejected(api, body, assert_error):
    assert_error(api.post("/auth/signup", body, format="json"), 400, "validation_error")


def test_signup_with_verified_email_is_rejected_in_any_case(api, seeker, assert_error):
    response = api.post(
        "/auth/signup", {**SIGNUP, "email": "SEEKER@Example.com"}, format="json"
    )
    assert_error(response, 409, "email_taken")


def test_repeated_signup_replaces_unverified_account(api, mailoutbox, assert_error):
    api.post("/auth/signup", {**SIGNUP, "password": "attacker-Pass1"}, format="json")
    response = api.post("/auth/signup", SIGNUP, format="json")
    assert_error(response, 429, "otp_cooldown")

    end_cooldown()
    response = api.post(
        "/auth/signup", {**SIGNUP, "role": "facilitator"}, format="json"
    )
    assert response.status_code == 201
    user = User.objects.get()
    assert user.check_password(PASSWORD)
    assert user.profile.role == "facilitator"


def test_expired_code_then_resend(api, mailoutbox, assert_error):
    api.post("/auth/signup", SIGNUP, format="json")
    old = sent_code(mailoutbox)
    EmailOTP.objects.update(expires_at=timezone.now())
    body = {"email": EMAIL, "otp": old}
    assert_error(api.post("/auth/verify-email", body, format="json"), 400, "otp_expired")

    # Inside the cooldown nothing is sent, and the response does not say so.
    assert api.post("/auth/resend-otp", {"email": EMAIL}, format="json").status_code == 200
    assert len(mailoutbox) == 1
    end_cooldown()
    assert api.post("/auth/resend-otp", {"email": EMAIL}, format="json").status_code == 200
    assert len(mailoutbox) == 2
    body["otp"] = sent_code(mailoutbox)
    assert api.post("/auth/verify-email", body, format="json").status_code == 200


def test_attempt_limit_blocks_even_the_right_code(api, mailoutbox, settings, assert_error):
    api.post("/auth/signup", SIGNUP, format="json")
    code = sent_code(mailoutbox)
    for _ in range(settings.OTP_MAX_ATTEMPTS):
        body = {"email": EMAIL, "otp": wrong_code(code)}
        response = api.post("/auth/verify-email", body, format="json")
        assert_error(response, 400, "otp_invalid")
    body = {"email": EMAIL, "otp": code}
    response = api.post("/auth/verify-email", body, format="json")
    assert_error(response, 400, "otp_attempts_exceeded")


def test_code_works_only_once_and_only_for_its_owner(api, mailoutbox, assert_error):
    api.post("/auth/signup", SIGNUP, format="json")
    code = sent_code(mailoutbox)
    other = {"email": "other@example.com", "otp": code}
    assert_error(api.post("/auth/verify-email", other, format="json"), 400, "otp_invalid")
    body = {"email": EMAIL, "otp": code}
    assert api.post("/auth/verify-email", body, format="json").status_code == 200
    assert_error(api.post("/auth/verify-email", body, format="json"), 400, "otp_invalid")


@pytest.mark.parametrize("email", ["seeker@example.com", "nobody@example.com"])
def test_resend_is_silent_for_verified_and_unknown(api, seeker, mailoutbox, email):
    response = api.post("/auth/resend-otp", {"email": email}, format="json")
    assert response.status_code == 200
    assert not mailoutbox


def test_mail_failure_is_reported_and_can_be_retried(api, mailoutbox, assert_error):
    with patch("accounts.services.send_mail", side_effect=OSError):
        response = api.post("/auth/signup", SIGNUP, format="json")
    assert_error(response, 503, "email_delivery_failed")
    api.post("/auth/resend-otp", {"email": EMAIL}, format="json")
    assert len(mailoutbox) == 1


@pytest.mark.parametrize("email", ["seeker@example.com", "nobody@example.com"])
def test_login_with_wrong_credentials(api, seeker, email, assert_error):
    response = api.post(
        "/auth/login", {"email": email, "password": "wrong"}, format="json"
    )
    assert_error(response, 401, "invalid_credentials")


def test_refresh_for_deleted_user(api, seeker, assert_error):
    body = {"email": seeker.email, "password": PASSWORD}
    refresh = api.post("/auth/login", body, format="json").data["refresh"]
    seeker.delete()
    response = api.post("/auth/refresh", {"refresh": refresh}, format="json")
    assert_error(response, 401, "no_active_account")


def test_auth_endpoints_are_throttled(api, assert_error):
    with patch.object(ScopedRateThrottle, "THROTTLE_RATES", {"auth": "2/min"}):
        for _ in range(2):
            api.post("/auth/login", {}, format="json")
        assert_error(api.post("/auth/login", {}, format="json"), 429, "throttled")


def test_unknown_url_and_bad_json_use_the_error_format(api, assert_error):
    response = api.get("/nope")
    assert response.status_code == 404
    assert response.json() == {"detail": "Not found.", "code": "not_found"}
    response = api.post("/auth/login", "{", content_type="application/json")
    assert_error(response, 400, "parse_error")


@pytest.mark.parametrize("path", ["/", "/health"])
def test_public_status_pages(api, path):
    response = api.get(path)
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


@pytest.mark.parametrize(("superuser", "status"), [(False, 403), (True, 200)])
def test_only_superusers_can_change_admin_password(client, superuser, status):
    user = User.objects.create_user("demo", is_staff=True, is_superuser=superuser)
    client.force_login(user)
    assert client.get("/admin/password_change/").status_code == status
