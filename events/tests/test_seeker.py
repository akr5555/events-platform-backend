from concurrent.futures import ThreadPoolExecutor

import pytest
from django.db import connection

from common.exceptions import Conflict
from events import services
from events.models import Enrollment

pytestmark = pytest.mark.django_db


def titles(response):
    assert response.status_code == 200, response.data
    return [row["title"] for row in response.data["results"]]


def test_search_filters(client_for, seeker, make_event, hours):
    make_event(title="Yoga", location="Berlin, Germany", language="German")
    make_event(title="Dance", description="Not yoga", starts_at=hours(72))
    make_event(title="Chess", location="Pune", starts_at=hours(48))
    client = client_for(seeker)

    def search(**params):
        return titles(client.get("/events", params))

    assert search() == ["Yoga", "Chess", "Dance"]
    assert search(location="berlin") == ["Yoga", "Dance"]
    assert search(language="german") == ["Yoga"]
    assert search(language="ger") == []
    assert search(q="YOGA") == ["Yoga", "Dance"]
    assert search(starts_after=hours(47).isoformat()) == ["Chess", "Dance"]
    assert search(starts_before=hours(49).isoformat()) == ["Yoga", "Chess"]
    assert search(q="yoga", location="berlin", language="english") == ["Dance"]
    assert search(q="100%") == []


def test_invalid_date_filter(client_for, seeker, assert_error):
    response = client_for(seeker).get("/events", {"starts_after": "tomorrow"})
    assert_error(response, 400, "validation_error")


def test_upcoming_events_come_first(client_for, seeker, make_event, hours):
    for title, offset in [("old", -50), ("later", 9), ("recent", -5), ("soon", 1)]:
        make_event(title=title, starts_at=hours(offset))
    client = client_for(seeker)
    assert titles(client.get("/events")) == ["soon", "later", "recent", "old"]
    assert titles(client.get("/events", {"ordering": "-starts_at"})) == [
        "later",
        "soon",
        "recent",
        "old",
    ]


def test_pagination(client_for, seeker, make_event):
    for index in range(3):
        make_event(title=str(index))
    client = client_for(seeker)
    first = client.get("/events", {"page_size": 2}).data
    assert first["count"] == 3
    assert first["previous"] is None
    second = client.get(first["next"]).data
    assert second["next"] is None
    assert [e["title"] for e in first["results"] + second["results"]] == ["0", "1", "2"]
    response = client.get("/events", {"page": 9})
    assert response.status_code == 404
    assert response.data["code"] == "not_found"


def test_enroll_cancel_and_enroll_again(client_for, seeker, make_event, assert_error):
    event = make_event(capacity=1)
    client = client_for(seeker)
    url = f"/events/{event.pk}/enroll"
    created = client.post(url)
    assert created.status_code == 201
    assert created.data["event"]["id"] == event.pk
    assert_error(client.post(url), 409, "already_enrolled")

    cancel = f"/enrollments/{created.data['id']}/cancel"
    assert client.post(cancel).data["status"] == "canceled"
    assert_error(client.post(cancel), 409, "already_canceled")
    assert client.post(url).status_code == 201
    assert Enrollment.objects.count() == 2


def test_enroll_errors(
    client_for, seeker, facilitator, make_user, make_event, hours, assert_error
):
    full = make_event(capacity=1)
    Enrollment.objects.create(event=full, seeker=make_user("first@example.com"))
    started = make_event(starts_at=hours(-0.5))
    client = client_for(seeker)
    assert_error(client.post(f"/events/{full.pk}/enroll"), 409, "event_full")
    assert_error(client.post(f"/events/{started.pk}/enroll"), 409, "event_started")
    assert_error(client.post("/events/999999/enroll"), 404, "not_found")
    assert_error(client.post(f"/events/{10**30}/enroll"), 404, "not_found")
    response = client_for(facilitator).post(f"/events/{full.pk}/enroll")
    assert_error(response, 403, "permission_denied")


def test_cancel_errors(client_for, seeker, make_user, make_event, hours, assert_error):
    enrollment = Enrollment.objects.create(event=make_event(), seeker=seeker)
    other = client_for(make_user("other@example.com"))
    assert_error(other.post(f"/enrollments/{enrollment.pk}/cancel"), 404, "not_found")

    started = make_event(starts_at=hours(-0.5))
    enrollment = Enrollment.objects.create(event=started, seeker=seeker)
    response = client_for(seeker).post(f"/enrollments/{enrollment.pk}/cancel")
    assert_error(response, 409, "event_started")


def test_past_and_upcoming_enrollments(
    client_for,
    seeker,
    facilitator,
    make_user,
    make_event,
    hours,
    assert_error,
    django_assert_num_queries,
):
    for title, offset in [("ended", -5), ("older", -9), ("live", -0.5), ("next", 5)]:
        event = make_event(title=title, starts_at=hours(offset))
        Enrollment.objects.create(event=event, seeker=seeker)
    Enrollment.objects.create(event=make_event(), seeker=seeker, status="canceled")
    Enrollment.objects.create(event=event, seeker=make_user("other@example.com"))

    def listed(path):
        rows = client_for(seeker).get(path).data["results"]
        return [row["event"]["title"] for row in rows]

    assert listed("/enrollments/past") == ["ended", "older"]
    with django_assert_num_queries(2):  # count, page
        assert listed("/enrollments/upcoming") == ["live", "next"]
    for path in ("/enrollments/past", "/enrollments/upcoming"):
        assert_error(client_for(facilitator).get(path), 403, "permission_denied")


@pytest.mark.django_db(transaction=True)
def test_parallel_enrollments_never_exceed_capacity(make_user, make_event):
    event = make_event(capacity=3)
    seekers = [make_user(f"s{index}@example.com") for index in range(8)]

    def attempt(seeker):
        try:
            services.enroll(seeker, event.pk)
            return "enrolled"
        except Conflict as exc:
            return exc.detail.code
        finally:
            connection.close()

    # Everyone tries twice at once, which also covers double submits.
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(attempt, seekers * 2))
    assert results.count("enrolled") == 3
    assert services.active_enrollments(event).count() == 3
