from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.urls import include, path


def index(request):
    return JsonResponse(
        {
            "name": "Events Platform API",
            "status": "ok",
            "docs": "https://github.com/akr5555/events-platform-backend#api",
        }
    )


def health(request):
    return JsonResponse({"status": "ok"})


def admin_password_change(request):
    # The demo login is shared, so it must not be able to lock others out.
    if not request.user.is_superuser:
        raise PermissionDenied
    return admin.site.password_change(request)


urlpatterns = [
    path("", index),
    path("admin/password_change/", admin_password_change),
    path("admin/", admin.site.urls),
    path("health", health),
    path("auth/", include("accounts.urls")),
    path("", include("events.urls")),
]

handler404 = "common.exceptions.not_found"
handler500 = "common.exceptions.server_error"
