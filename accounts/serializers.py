from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken

from .models import Role


class NormalizedEmailField(serializers.EmailField):
    """Lower-cases addresses so that one mailbox maps to one account."""

    def __init__(self, **kwargs):
        # The address is also stored as the username, which allows 150 characters.
        kwargs.setdefault("max_length", 150)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        return super().to_internal_value(data).lower()


class SignupSerializer(serializers.Serializer):
    email = NormalizedEmailField()
    password = serializers.CharField(
        write_only=True, max_length=128, trim_whitespace=False
    )
    role = serializers.ChoiceField(choices=Role.choices)

    def to_internal_value(self, data):
        # The brief writes the roles as "Seeker" and "Facilitator".
        if hasattr(data, "get") and isinstance(data.get("role"), str):
            data = {**data, "role": data["role"].lower()}
        return super().to_internal_value(data)

    def validate(self, attrs):
        if "username" in self.initial_data:
            raise serializers.ValidationError(
                {"username": "This field is not accepted. Sign up with an email."}
            )
        try:
            validate_password(attrs["password"], User(email=attrs["email"]))
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": exc.messages}) from exc
        return attrs


class VerifyEmailSerializer(serializers.Serializer):
    email = NormalizedEmailField()
    otp = serializers.RegexField(
        r"^[0-9]{6}\Z", error_messages={"invalid": "Enter the 6-digit code."}
    )


class ResendOTPSerializer(serializers.Serializer):
    email = NormalizedEmailField()


class LoginSerializer(serializers.Serializer):
    email = NormalizedEmailField()
    password = serializers.CharField(
        write_only=True, max_length=128, trim_whitespace=False
    )

    def validate(self, attrs):
        user = authenticate(
            self.context["request"],
            username=attrs["email"],
            password=attrs["password"],
        )
        profile = getattr(user, "profile", None)
        if profile is None:
            raise AuthenticationFailed(
                "Incorrect email or password.", "invalid_credentials"
            )
        # Checked after the password, so it reveals nothing to a stranger.
        if not profile.is_verified:
            raise PermissionDenied(
                "Verify your email before logging in.", "email_not_verified"
            )
        refresh = RefreshToken.for_user(user)
        return {"access": str(refresh.access_token), "refresh": str(refresh)}


class RefreshSerializer(TokenRefreshSerializer):
    def validate(self, attrs):
        try:
            return super().validate(attrs)
        except User.DoesNotExist as exc:
            # simplejwt 5.5.1 lets this escape as a 500 for deleted users.
            raise AuthenticationFailed(
                self.error_messages["no_active_account"], "no_active_account"
            ) from exc
