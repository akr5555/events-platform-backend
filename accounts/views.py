from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenRefreshView

from . import services
from .serializers import (
    LoginSerializer,
    RefreshSerializer,
    ResendOTPSerializer,
    SignupSerializer,
    VerifyEmailSerializer,
)


class AuthView(APIView):
    """Base for the public auth endpoints."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"
    serializer_class = None

    def get_authenticate_header(self, request):
        # Without authenticators DRF would turn every 401 into a 403.
        return 'Bearer realm="api"'

    def get_validated_data(self):
        serializer = self.serializer_class(
            data=self.request.data, context={"request": self.request}
        )
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data


class SignupView(AuthView):
    serializer_class = SignupSerializer

    def post(self, request):
        data = self.get_validated_data()
        user = services.signup(**data)
        return Response(
            {
                "id": user.pk,
                "email": user.email,
                "role": data["role"],
                "detail": "Account created. Check your email for the code.",
            },
            status=status.HTTP_201_CREATED,
        )


class VerifyEmailView(AuthView):
    serializer_class = VerifyEmailSerializer

    def post(self, request):
        data = self.get_validated_data()
        services.verify_email(data["email"], data["otp"])
        return Response({"detail": "Email verified. You can now log in."})


class ResendOTPView(AuthView):
    serializer_class = ResendOTPSerializer

    def post(self, request):
        services.resend_otp(self.get_validated_data()["email"])
        return Response(
            {"detail": "If the address needs verification, a new code was sent."}
        )


class LoginView(AuthView):
    serializer_class = LoginSerializer

    def post(self, request):
        return Response(self.get_validated_data())


class RefreshView(TokenRefreshView):
    serializer_class = RefreshSerializer
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"
