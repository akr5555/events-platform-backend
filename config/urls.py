from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path


def health(request):
    return JsonResponse({"status": "ok"})


urlpatterns = [
    path("admin/", admin.site.urls),
    path("health", health),
    path("auth/", include("accounts.urls")),
    path("", include("events.urls")),
]

handler404 = "common.exceptions.not_found"
handler500 = "common.exceptions.server_error"
