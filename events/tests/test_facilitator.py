import pytest

from accounts.models import Role
from events.models import Enrollment, Event

pytestmark = pytest.mark.django_db


@pytest.fixture
def body(hours):
    return {
        "title": "Yoga",
        "description": "Morning yoga",
        "language": "English",
        "location": "Pune",
        "starts_at": hours(5).isoformat(),
        "ends_at": hours(6).isoformat(),
        "capacity": 10,
    }


def test_crud(client_for, facilitator, body):
    client = client_for(facilitator)
    created = client.post("/events", body, format="json")
    assert created.status_code == 201
    assert created.data["created_by"] == facilitator.pk
    assert created.data["starts_at"].endswith("Z")

    url = f"/events/{created.data['id']}"
    assert client.get(url).data["title"] == "Yoga"
    assert client.patch(url, {"title": "New"}, format="json").data["title"] == "New"
    assert client.put(url, body, format="json").data["title"] == "Yoga"
    assert client.delete(url).status_code == 204
    assert not Event.objects.exists()


def test_capacity_is_optional(client_for, facilitator, body):
    del body["capacity"]
    response = client_for(facilitator).post("/events", body, format="json")
    assert response.status_code == 201
    assert response.data["capacity"] is None


def test_created_by_cannot_be_chosen(client_for, facilitator, seeker, body):
    body["created_by"] = seeker.pk
    response = client_for(facilitator).post("/events", body, format="json")
    assert response.data["created_by"] == facilitator.pk


@pytest.mark.parametrize(
    "change",
    [
        {"title": ""},
        {"capacity": 0},
        {"capacity": 10**12},
        {"starts_at": "2020-01-01T00:00:00Z"},
        {"ends_at": "2020-01-01T00:00:00Z"},
        {"starts_at": "soon"},
    ],
)
def test_invalid_events(client_for, facilitator, body, assert_error, change):
    response = client_for(facilitator).post("/events", {**body, **change}, format="json")
    assert_error(response, 400, "validation_error")


def test_partial_update_checks_dates_against_saved_values(
    client_for, facilitator, make_event, hours, assert_error
):
    event = make_event()
    change = {"ends_at": hours(23).isoformat()}
    response = client_for(facilitator).patch(f"/events/{event.pk}", change, format="json")
    assert_error(response, 400, "validation_error")


def test_started_event_can_still_be_edited(client_for, facilitator, make_event, hours):
    event = make_event(starts_at=hours(-0.5))
    client = client_for(facilitator)
    current = client.get(f"/events/{event.pk}").data
    response = client.put(
        f"/events/{event.pk}", {**current, "title": "New"}, format="json"
    )
    assert response.status_code == 200


@pytest.mark.parametrize("method", ["put", "patch", "delete"])
def test_only_the_creator_can_change_an_event(
    client_for, make_user, seeker, make_event, assert_error, method
):
    event = make_event()
    for user in (make_user("other@example.com", Role.FACILITATOR), seeker):
        response = getattr(client_for(user), method)(
            f"/events/{event.pk}", {"title": "Hacked"}, format="json"
        )
        assert_error(response, 403, "permission_denied")
    event.refresh_from_db()
    assert event.title == "Breathwork"


def test_seekers_cannot_create_or_list_own(client_for, seeker, body, assert_error):
    client = client_for(seeker)
    assert_error(client.post("/events", body, format="json"), 403, "permission_denied")
    assert_error(client.get("/events/mine"), 403, "permission_denied")


def test_authentication_and_role_are_required(api, client_for, make_user, assert_error):
    assert_error(api.get("/events"), 401, "not_authenticated")
    api.credentials(HTTP_AUTHORIZATION="Bearer nonsense")
    assert_error(api.get("/events"), 401, "token_not_valid")
    unverified = client_for(make_user("u@example.com", verified=False))
    assert_error(unverified.get("/events"), 403, "permission_denied")


def test_my_events_with_counts(
    client_for, facilitator, make_user, make_event, django_assert_num_queries
):
    limited = make_event(capacity=3)
    unlimited = make_event(capacity=None)
    make_event(created_by=make_user("other@example.com", Role.FACILITATOR))
    for index, status in enumerate(["enrolled", "enrolled", "canceled"]):
        user = make_user(f"s{index}@example.com")
        Enrollment.objects.create(event=limited, seeker=user, status=status)

    client = client_for(facilitator)
    with django_assert_num_queries(2):
        data = client.get("/events/mine").data
    assert set(data) == {"count", "next", "previous", "results"}
    rows = {row["id"]: row for row in data["results"]}
    assert set(rows) == {limited.pk, unlimited.pk}
    assert rows[limited.pk]["total_enrollments"] == 2
    assert rows[limited.pk]["available_seats"] == 1
    assert rows[unlimited.pk]["total_enrollments"] == 0
    assert rows[unlimited.pk]["available_seats"] is None


def test_capacity_cannot_drop_below_enrollments(
    client_for, facilitator, make_user, make_event, assert_error
):
    event = make_event(capacity=5)
    for index in range(2):
        user = make_user(f"s{index}@example.com")
        Enrollment.objects.create(event=event, seeker=user)
    client = client_for(facilitator)
    url = f"/events/{event.pk}"
    response = client.patch(url, {"capacity": 1}, format="json")
    assert_error(response, 409, "capacity_below_enrollments")
    assert client.patch(url, {"capacity": 2}, format="json").status_code == 200
    assert client.patch(url, {"capacity": None}, format="json").status_code == 200


def test_moving_an_event_resets_reminders(
    client_for, facilitator, seeker, make_event, hours
):
    event = make_event()
    enrollment = Enrollment.objects.create(
        event=event, seeker=seeker, reminder_sent_at=hours(0)
    )
    client = client_for(facilitator)
    client.patch(f"/events/{event.pk}", {"title": "New"}, format="json")
    enrollment.refresh_from_db()
    assert enrollment.reminder_sent_at

    times = {"starts_at": hours(48).isoformat(), "ends_at": hours(49).isoformat()}
    client.patch(f"/events/{event.pk}", times, format="json")
    enrollment.refresh_from_db()
    assert enrollment.reminder_sent_at is None
