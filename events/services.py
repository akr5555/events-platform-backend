"""Writes that must stay correct under concurrency.

Everything that depends on the number of enrollments first locks the event row,
so enrollments and edits of one event run one after the other.
"""

from django.db import transaction

from common.exceptions import Conflict

from .models import Enrollment, Event


def active_enrollments(event):
    return event.enrollments.filter(status=Enrollment.Status.ENROLLED)


@transaction.atomic
def update_event(serializer):
    """Save a validated change. The caller must hold the lock on the event."""
    old_start = serializer.instance.starts_at
    capacity = serializer.validated_data.get("capacity")
    if capacity is not None:
        enrolled = active_enrollments(serializer.instance).count()
        if capacity < enrolled:
            raise Conflict(
                f"Capacity cannot be lower than the {enrolled} active enrollments.",
                "capacity_below_enrollments",
            )
    event = serializer.save()
    if event.starts_at != old_start:
        # The event was moved, so its seekers need a reminder for the new time.
        active_enrollments(event).update(reminder_sent_at=None)
    return event


@transaction.atomic
def delete_event(event):
    # Without the lock, an enrollment made during the delete would break it.
    Event.objects.select_for_update().filter(pk=event.pk).first()
    event.delete()
