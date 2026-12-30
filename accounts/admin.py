from django.contrib import admin

from .models import Profile


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "role", "email_verified_at")
    list_filter = ("role",)
    search_fields = ("user__email",)
    raw_id_fields = ("user",)
