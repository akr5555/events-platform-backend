from django.conf import settings
from django.db import models


class Role(models.TextChoices):
    SEEKER = "seeker", "Seeker"
    FACILITATOR = "facilitator", "Facilitator"


class Profile(models.Model):
    """Extends Django's default User with a role and email verification state."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile"
    )
    role = models.CharField(max_length=20, choices=Role.choices)
    email_verified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user} ({self.role})"

    @property
    def is_verified(self):
        return self.email_verified_at is not None


class EmailOTP(models.Model):
    """The single active verification code of a user. Only a keyed hash is stored."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="email_otp"
    )
    code_hash = models.CharField(max_length=64)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    sent_at = models.DateTimeField()

    def __str__(self):
        return f"OTP for {self.user}"
