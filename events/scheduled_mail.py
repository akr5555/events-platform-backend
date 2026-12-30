"""Follow-up and reminder emails, sent by the send_scheduled_emails command.

What is due is worked out from the database on every run, and each enrollment
records what it was sent. Restarts lose nothing and repeated runs send nothing
twice.
"""

import logging
from datetime import timedelta

from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from .models import Enrollment

logger = logging.getLogger(__name__)

FOLLOWUP_DELAY = timedelta(hours=1)
REMINDER_LEAD = timedelta(hours=1)
# After a long outage, skip follow-ups that would arrive absurdly late.
FOLLOWUP_MAX_AGE = timedelta(hours=24)


def _format_start(event):
    return f"{event.starts_at:%d %b %Y, %H:%M} UTC"


def _followup(event):
    return (
        f"Thanks for enrolling in {event.title}",
        f"You enrolled in {event.title}.\n\n"
        f"Starts: {_format_start(event)}\nLocation: {event.location}\n\n"
        "If your plans change, please cancel so somebody else can take the seat.",
    )


def _reminder(event):
    return (
        f"{event.title} starts soon",
        f"{event.title} starts at {_format_start(event)}.\n\n"
        f"Location: {event.location}",
    )


def due_followups(now):
    return Enrollment.objects.filter(
        status=Enrollment.Status.ENROLLED,
        followup_sent_at__isnull=True,
        created_at__lte=now - FOLLOWUP_DELAY,
        created_at__gt=now - FOLLOWUP_MAX_AGE,
    )


def due_reminders(now):
    return Enrollment.objects.filter(
        status=Enrollment.Status.ENROLLED,
        reminder_sent_at__isnull=True,
        event__starts_at__gt=now,
        event__starts_at__lte=now + REMINDER_LEAD,
    )


def _send_due(due, build_message, sent_field):
    sent = 0
    for pk in list(due(timezone.now()).values_list("pk", flat=True)):
        try:
            with transaction.atomic():
                # Checked again under a lock: the enrollment may have been
                # canceled, or another process may be sending this email.
                enrollment = (
                    due(timezone.now())
                    .filter(pk=pk)
                    .select_related("event", "seeker")
                    .select_for_update(of=("self",), skip_locked=True)
                    .first()
                )
                if enrollment is None:
                    continue
                subject, body = build_message(enrollment.event)
                # Titles may contain line breaks, which are illegal in headers.
                subject = " ".join(subject.split())
                send_mail(subject, body, None, [enrollment.seeker.email])
                Enrollment.objects.filter(pk=pk).update(**{sent_field: timezone.now()})
                sent += 1
        except Exception:
            # One bad address must not stop the others. The next run retries.
            logger.exception("Could not send %s for enrollment %s", sent_field, pk)
    return sent


def send_due_emails():
    return {
        "followups": _send_due(due_followups, _followup, "followup_sent_at"),
        "reminders": _send_due(due_reminders, _reminder, "reminder_sent_at"),
    }
