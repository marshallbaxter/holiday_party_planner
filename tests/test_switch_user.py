"""Tests for the Switch User tool being limited to listed accounts."""
import pytest
from app import db
from app.models import Person

ALLOWED = "boss@example.com"


@pytest.fixture
def people(app):
    app.config["SWITCH_USER_EMAILS"] = [ALLOWED]
    boss = Person(first_name="Boss", last_name="Allowed", email="Boss@Example.com", role="adult")
    boss.set_password("pw12345678")
    host = Person(first_name="Hosty", last_name="Host", email="host@example.com", role="adult")
    host.set_password("pw12345678")
    guest = Person(first_name="Gina", last_name="Guest", email="gina@example.com", role="adult")
    db.session.add_all([boss, host, guest])
    db.session.commit()
    return boss, host, guest


def sign_in(client, person):
    with client.session_transaction() as sess:
        sess["person_id"] = person.id


def switch(client, person):
    return client.post(f"/organizer/dev/switch-user/{person.id}", data={"next": "/organizer/"})


def signed_in_as(client):
    with client.session_transaction() as sess:
        return sess.get("person_id")


def test_visitor_without_login_gets_404(client, people):
    boss, host, guest = people
    assert switch(client, host).status_code == 404
    assert signed_in_as(client) is None


def test_other_signed_in_user_gets_404(client, people):
    boss, host, guest = people
    sign_in(client, host)
    assert switch(client, boss).status_code == 404
    assert signed_in_as(client) == host.id


def test_listed_account_can_switch_and_back(client, people):
    boss, host, guest = people
    sign_in(client, boss)
    assert switch(client, host).status_code == 302
    assert signed_in_as(client) == host.id
    # Still allowed while acting as the host, so they can switch back
    assert switch(client, boss).status_code == 302
    assert signed_in_as(client) == boss.id


def test_cannot_switch_into_passwordless_guest(client, people):
    boss, host, guest = people
    sign_in(client, boss)
    switch(client, guest)
    assert signed_in_as(client) == boss.id


def test_menu_only_shown_to_listed_account(client, people):
    boss, host, guest = people
    sign_in(client, host)
    assert b"Switch User" not in client.get("/organizer/").data
    sign_in(client, boss)
    assert b"Switch User" in client.get("/organizer/").data


def test_nobody_can_switch_when_list_empty(app, client, people):
    boss, host, guest = people
    app.config["SWITCH_USER_EMAILS"] = []
    sign_in(client, boss)
    assert switch(client, host).status_code == 404


def test_fresh_login_forgets_earlier_switch(client, people):
    boss, host, guest = people
    sign_in(client, boss)
    switch(client, host)
    client.get("/organizer/logout")
    client.post("/organizer/login", data={"email": "host@example.com", "password": "pw12345678"})
    assert signed_in_as(client) == host.id
    assert switch(client, boss).status_code == 404
