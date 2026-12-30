from django.conf import settings
from django.contrib.postgres.indexes import GinIndex, OpClass
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Case, Count, F, Q, Value, When
from django.db.models.functions import Upper
from django.utils import timezone


def trigram_index(field, name):
    # Django compiles icontains to UPPER(column) LIKE UPPER('%...%').
    return GinIndex(OpClass(Upper(field), name="gin_trgm_ops"), name=name)


class EventQuerySet(models.QuerySet):
    def upcoming_first(self):
        """Upcoming events, soonest first, then the rest, most recent first."""
        upcoming = Q(starts_at__gte=timezone.now())
        return self.order_by(
            Case(When(upcoming, then=Value(0)), default=Value(1)),
            Case(When(upcoming, then=F("starts_at"))),
            "-starts_at",
            "id",
        )

    def with_enrollment_count(self):
        return self.annotate(
            total_enrollments=Count(
                "enrollments", filter=Q(enrollments__status=Enrollment.Status.ENROLLED)
            )
        )


class Event(models.Model):
    title = models.CharField(max_length=200)
    description = models.TextField(max_length=10_000)
    language = models.CharField(max_length=50)
    location = models.CharField(max_length=200)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    capacity = models.PositiveIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1)],
        help_text="Leave empty for unlimited seats.",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="events"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = EventQuerySet.as_manager()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(ends_at__gt=F("starts_at")), name="event_ends_after_start"
            ),
            models.CheckConstraint(
                condition=Q(capacity__isnull=True) | Q(capacity__gte=1),
                name="event_capacity_positive",
            ),
        ]
        indexes = [
            models.Index(fields=["starts_at"], name="event_starts_at_idx"),
            models.Index(
                Upper("language"), F("starts_at"), name="event_language_starts_idx"
            ),
            trigram_index("location", "event_location_trgm_idx"),
            trigram_index("title", "event_title_trgm_idx"),
            trigram_index("description", "event_description_trgm_idx"),
        ]

    def __str__(self):
        return self.title


class Enrollment(models.Model):
    class Status(models.TextChoices):
        ENROLLED = "enrolled", "Enrolled"
        CANCELED = "canceled", "Canceled"

    event = models.ForeignKey(
        Event, on_delete=models.CASCADE, related_name="enrollments"
    )
    seeker = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="enrollments"
    )
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.ENROLLED
    )
    followup_sent_at = models.DateTimeField(null=True, blank=True, editable=False)
    reminder_sent_at = models.DateTimeField(null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            # Only active enrollments are unique, so a seeker can cancel and
            # enroll again while the canceled rows remain as history.
            models.UniqueConstraint(
                fields=["event", "seeker"],
                condition=Q(status="enrolled"),
                name="unique_active_enrollment",
            ),
        ]
        indexes = [
            # Used by the job that sends follow-up emails.
            models.Index(
                fields=["created_at"],
                condition=Q(status="enrolled", followup_sent_at__isnull=True),
                name="enrollment_followup_due_idx",
            ),
        ]

    def __str__(self):
        return f"{self.seeker} -> {self.event} ({self.status})"
