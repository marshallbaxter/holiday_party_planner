"""Tests for hosts adding potluck items for guests, and for staying signed in."""
import pytest
from app import db
from app.models import (
    Person, Household, HouseholdMembership, EventInvitation, PotluckItem, PotluckClaim
)
from app.services.potluck_service import PotluckService


@pytest.fixture
def guest(app, sample_event):
    """A guest in a second invited household."""
    person = Person(first_name="Sue", last_name="Guest", email="sue@example.com", role="adult")
    household = Household(name="Guest Household")
    db.session.add_all([person, household])
    db.session.commit()
    db.session.add(HouseholdMembership(person=person, household=household, role="adult"))
    db.session.add(EventInvitation(event_id=sample_event.id, household_id=household.id))
    db.session.commit()
    return person


@pytest.fixture
def host_client(client, sample_person, sample_event):
    """A client signed in as the event's host."""
    with client.session_transaction() as sess:
        sess["person_id"] = sample_person.id
    return client


def potluck_url(event, suffix=""):
    return f"/organizer/event/{event.uuid}/potluck{suffix}"


def test_event_guests_lists_invited_people(sample_event, guest):
    names = [p.full_name for p in PotluckService.get_event_guests(sample_event)]
    assert "Sue Guest" in names


def test_host_adds_new_item_for_guest(host_client, sample_event, guest):
    resp = host_client.post(potluck_url(sample_event, "/host-add"), data={
        "host-person_id": guest.id,
        "host-suggested_item_id": 0,
        "host-name": "Spinach dip",
        "host-category": "side",
        "host-dietary_tags": "vegetarian, gluten-free",
        "host-notes": "From her email",
    })
    assert resp.status_code == 302

    item = PotluckItem.query.filter_by(name="Spinach dip").one()
    assert item.event_id == sample_event.id
    assert item.is_suggested is False
    assert item.category == "side"
    assert item.contributor_ids == [guest.id]
    assert item.created_by_person_id == guest.id
    assert item.get_dietary_tags_list() == ["vegetarian", "gluten-free"]

    page = host_client.get(potluck_url(sample_event))
    assert b"Spinach dip" in page.data
    assert b"Sue Guest" in page.data


def test_host_signs_guest_up_for_suggested_item(host_client, sample_event, guest):
    suggested = PotluckService.create_suggested_item(sample_event, "Appetizer", category="side")
    resp = host_client.post(potluck_url(sample_event, "/host-add"), data={
        "host-person_id": guest.id,
        "host-suggested_item_id": suggested.id,
        "host-name": "Deviled eggs",
    })
    assert resp.status_code == 302
    claim = PotluckClaim.query.filter_by(potluck_item_id=suggested.id, person_id=guest.id).one()
    assert claim.notes == "Deviled eggs"

    # A second time is reported, not duplicated
    host_client.post(potluck_url(sample_event, "/host-add"), data={
        "host-person_id": guest.id,
        "host-suggested_item_id": suggested.id,
    })
    assert PotluckClaim.query.filter_by(potluck_item_id=suggested.id).count() == 1


def test_new_item_needs_a_name(host_client, sample_event, guest):
    host_client.post(potluck_url(sample_event, "/host-add"), data={
        "host-person_id": guest.id,
        "host-suggested_item_id": 0,
        "host-name": "",
    })
    assert PotluckItem.query.filter_by(event_id=sample_event.id).count() == 0


def test_cannot_add_for_someone_not_invited(host_client, sample_event):
    stranger = Person(first_name="Not", last_name="Invited", email="x@example.com", role="adult")
    db.session.add(stranger)
    db.session.commit()
    host_client.post(potluck_url(sample_event, "/host-add"), data={
        "host-person_id": stranger.id,
        "host-suggested_item_id": 0,
        "host-name": "Chips",
    })
    assert PotluckItem.query.filter_by(name="Chips").count() == 0


def test_guest_cannot_use_host_add(client, sample_event, guest):
    with client.session_transaction() as sess:
        sess["person_id"] = guest.id
    client.post(potluck_url(sample_event, "/host-add"), data={
        "host-person_id": guest.id,
        "host-suggested_item_id": 0,
        "host-name": "Chips",
    })
    assert PotluckItem.query.filter_by(name="Chips").count() == 0


def test_host_removes_guest_item(host_client, sample_event, guest):
    item, _ = PotluckService.host_add_item_for_guest(sample_event, guest, name="Rolls")
    host_client.post(potluck_url(sample_event, f"/item/{item.id}/delete"))
    assert db.session.get(PotluckItem, item.id) is None


# ---- Staying signed in ----

def test_site_name_sends_signed_in_host_to_dashboard(host_client):
    resp = host_client.get("/")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/organizer/")


def test_homepage_still_shows_for_visitors(client):
    assert client.get("/").status_code == 200


def test_login_page_skipped_when_signed_in(host_client):
    resp = host_client.get("/organizer/login")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/organizer/")


def test_login_returns_to_requested_page(client, sample_person, sample_event):
    sample_person.set_password("secret123")
    db.session.commit()
    target = potluck_url(sample_event)

    resp = client.get(target)
    assert resp.status_code == 302
    assert "next=" in resp.headers["Location"]

    resp = client.post("/organizer/login", data={
        "email": sample_person.email, "password": "secret123", "next": target,
    })
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith(target)


def test_login_ignores_offsite_next(client, sample_person):
    sample_person.set_password("secret123")
    db.session.commit()
    resp = client.post("/organizer/login", data={
        "email": sample_person.email, "password": "secret123", "next": "//evil.example.com/",
    })
    assert resp.headers["Location"].endswith("/organizer/")
