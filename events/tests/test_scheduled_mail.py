from datetime import timedelta
from unittest.mock import patch

import pytest
from django.core import mail
from django.core.management import call_command
from django.utils import timezone

from events.models import Enrollment
from events.scheduled_mail import send_due_emails

pytestmark = pytest.mark.django_db


@pytest.fixture
def enroll(seeker, make_event):
    def make(enrolled_ago=timedelta(0), user=None, status="enrolled", **event):
        enrollment = Enrollment.objects.create(
            event=make_event(**event), seeker=user or seeker, status=status
        )
        Enrollment.objects.filter(pk=enrollment.pk).update(
            created_at=timezone.now() - enrolled_ago
        )
        return enrollment

    return make


@pytest.mark.parametrize(
    ("minutes", "count"), [(59, 0), (61, 1), (23 * 60, 1), (25 * 60, 0)]
)
def test_followup_one_hour_after_enrolling(enroll, mailoutbox, minutes, count):
    enroll(timedelta(minutes=minutes))
    assert send_due_emails() == {"followups": count, "reminders": 0}
    assert len(mailoutbox) == count


@pytest.mark.parametrize(("minutes", "count"), [(62, 0), (59, 1), (5, 1), (-1, 0)])
def test_reminder_one_hour_before_start(enroll, mailoutbox, minutes, count):
    enroll(starts_at=timezone.now() + timedelta(minutes=minutes))
    assert send_due_emails() == {"followups": 0, "reminders": count}
    assert len(mailoutbox) == count


def test_each_email_is_sent_once(enroll, seeker, mailoutbox):
    enroll(timedelta(hours=2), starts_at=timezone.now() + timedelta(minutes=30))
    call_command("send_scheduled_emails")
    call_command("send_scheduled_emails")
    assert len(mailoutbox) == 2
    assert all(message.to == [seeker.email] for message in mailoutbox)


def test_canceled_enrollments_get_nothing(enroll, mailoutbox):
    enroll(
        timedelta(hours=2),
        status="canceled",
        starts_at=timezone.now() + timedelta(minutes=30),
    )
    send_due_emails()
    assert not mailoutbox


def test_line_break_in_title_does_not_break_the_subject(enroll, mailoutbox):
    enroll(timedelta(hours=2), title="Two\nlines")
    send_due_emails()
    assert mailoutbox[0].subject == "Thanks for enrolling in Two lines"


def test_one_failure_does_not_stop_others_and_is_retried(
    enroll, make_user, mailoutbox
):
    enroll(timedelta(hours=2), user=make_user("bad@example.com"))
    enroll(timedelta(hours=2), user=make_user("good@example.com"))

    def flaky(subject, body, sender, recipients):
        if recipients == ["bad@example.com"]:
            raise OSError
        return mail.send_mail(subject, body, sender, recipients)

    with patch("events.scheduled_mail.send_mail", side_effect=flaky):
        assert send_due_emails()["followups"] == 1
    assert send_due_emails()["followups"] == 1
    assert [m.to[0] for m in mailoutbox] == ["good@example.com", "bad@example.com"]
