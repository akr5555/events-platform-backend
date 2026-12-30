from django.contrib import admin

from .models import Enrollment, Event


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ("title", "language", "location", "starts_at", "created_by")
    list_filter = ("language",)
    search_fields = ("title", "location")
    raw_id_fields = ("created_by",)


@admin.register(Enrollment)
class EnrollmentAdmin(admin.ModelAdmin):
    list_display = ("event", "seeker", "status", "created_at")
    list_filter = ("status",)
    raw_id_fields = ("event", "seeker")
