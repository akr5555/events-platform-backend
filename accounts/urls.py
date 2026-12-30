from django.urls import path

from . import views

urlpatterns = [
    path("signup", views.SignupView.as_view()),
    path("verify-email", views.VerifyEmailView.as_view()),
    path("resend-otp", views.ResendOTPView.as_view()),
    path("login", views.LoginView.as_view()),
    path("refresh", views.RefreshView.as_view()),
]
