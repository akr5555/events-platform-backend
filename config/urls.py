from django.contrib import admin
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


urlpatterns = [
    path("", index),
    path("admin/", admin.site.urls),
    path("health", health),
    path("auth/", include("accounts.urls")),
    path("", include("events.urls")),
]

handler404 = "common.exceptions.not_found"
handler500 = "common.exceptions.server_error"
