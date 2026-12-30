import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import User
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from rest_framework import status
from rest_framework.exceptions import APIException, Throttled

from common.exceptions import Conflict

from .models import EmailOTP, Profile

logger = logging.getLogger(__name__)


class OTPError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST


class EmailDeliveryFailed(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "The verification email could not be sent. Request a new code."
    default_code = "email_delivery_failed"


def _hash_code(user, code):
    # A plain hash of 6 digits is trivially reversible, so key it with SECRET_KEY.
    return salted_hmac(
        "accounts.email_otp", f"{user.pk}:{code}", algorithm="sha256"
    ).hexdigest()


def _in_cooldown(user):
    cooldown = timedelta(seconds=settings.OTP_RESEND_COOLDOWN_SECONDS)
    return EmailOTP.objects.filter(
        user=user, sent_at__gt=timezone.now() - cooldown
    ).exists()


def _issue_otp(user):
    code = f"{secrets.randbelow(1_000_000):06d}"
    now = timezone.now()
    EmailOTP.objects.update_or_create(
        user=user,
        defaults={
            "code_hash": _hash_code(user, code),
            "expires_at": now + timedelta(seconds=settings.OTP_TTL_SECONDS),
            "attempts": 0,
            "sent_at": now,
        },
    )
    return code


def _send_otp(user, code):
    minutes = max(1, settings.OTP_TTL_SECONDS // 60)
    try:
        send_mail(
            "Verify your email",
            f"Your verification code is {code}. It expires in {minutes} minutes.",
            None,
            [user.email],
        )
    except Exception as exc:
        logger.exception("Could not send OTP email to user %s", user.pk)
        # Let the user ask for another code straight away.
        EmailOTP.objects.filter(user=user).delete()
        raise EmailDeliveryFailed() from exc


def signup(email, password, role):
    """Create an unverified user and email them a code.

    Signing up again with an address that was never verified replaces the earlier
    password and role. Otherwise anyone could reserve somebody else's address.
    """
    try:
        with transaction.atomic():
            user, created = User.objects.select_for_update(of=("self",)).get_or_create(
                username=email, defaults={"email": email}
            )
            if created:
                Profile.objects.create(user=user, role=role)
            else:
                profile = Profile.objects.filter(user=user).first()
                if profile is None or profile.is_verified:
                    raise Conflict("This email is already registered.", "email_taken")
                if _in_cooldown(user):
                    raise Throttled(
                        detail="A code was sent recently. Wait before trying again.",
                        code="otp_cooldown",
                    )
                profile.role = role
                profile.save(update_fields=["role", "updated_at"])
            user.set_password(password)
            user.save(update_fields=["password"])
            code = _issue_otp(user)
    except IntegrityError as exc:
        raise Conflict("This email is already registered.", "email_taken") from exc

    # Sent after the commit, so a slow mail server never holds database locks.
    _send_otp(user, code)
    return user


def resend_otp(email):
    """Send a new code if the address needs one. Silent otherwise."""
    with transaction.atomic():
        user = (
            User.objects.select_for_update(of=("self",))
            .filter(username=email, profile__email_verified_at__isnull=True)
            .filter(profile__isnull=False)
            .first()
        )
        if user is None or _in_cooldown(user):
            return
        code = _issue_otp(user)
    _send_otp(user, code)


def verify_email(email, code):
    error = _check_otp(email, code)
    # Raised outside the transaction so the attempt counter is not rolled back.
    if error:
        raise error


@transaction.atomic
def _check_otp(email, code):
    invalid = OTPError("The code is invalid.", "otp_invalid")
    # The row lock makes parallel guesses count one by one.
    otp = (
        EmailOTP.objects.select_for_update(of=("self",))
        .select_related("user")
        .filter(user__username=email)
        .first()
    )
    if otp is None:
        return invalid
    if otp.attempts >= settings.OTP_MAX_ATTEMPTS:
        return OTPError(
            "Too many wrong attempts. Request a new code.", "otp_attempts_exceeded"
        )
    if otp.expires_at <= timezone.now():
        return OTPError("The code has expired. Request a new code.", "otp_expired")
    if not constant_time_compare(otp.code_hash, _hash_code(otp.user, code)):
        otp.attempts += 1
        otp.save(update_fields=["attempts"])
        return invalid

    Profile.objects.filter(user=otp.user).update(email_verified_at=timezone.now())
    otp.delete()
    return None
