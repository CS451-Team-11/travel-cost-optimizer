"""Profile and change-password API (in-memory SQLite, same setup as test_6)."""

import pytest

from tests.test_6_auth_trips import client, signup  # noqa: F401

PROFILE = "/api/v1/auth/profile"
CHANGE = "/api/v1/auth/change-password"


@pytest.mark.integration
class TestProfile:
    def test_requires_sign_in(self, client):
        assert client.get(PROFILE).status_code == 401
        assert client.put(PROFILE, json={"firstName": "A"}).status_code == 401

    def test_get_defaults_to_registered_name(self, client):
        h = signup(client, "a@example.com", "Alex")
        r = client.get(PROFILE, headers=h)
        assert r.status_code == 200
        assert r.json() == {"email": "a@example.com", "firstName": "Alex", "lastName": None, "bio": None}

    def test_update_persists_and_changes_display_name(self, client):
        h = signup(client, "a@example.com", "Alex")
        r = client.put(
            PROFILE, headers=h,
            json={"firstName": " Alexa ", "lastName": "Smith", "bio": "Loves road trips."},
        )
        assert r.status_code == 200
        assert r.json()["firstName"] == "Alexa" and r.json()["lastName"] == "Smith"
        assert client.get(PROFILE, headers=h).json()["bio"] == "Loves road trips."
        assert client.get("/api/v1/auth/me", headers=h).json()["name"] == "Alexa"

    def test_blank_optional_fields_are_cleared(self, client):
        h = signup(client, "a@example.com")
        client.put(PROFILE, headers=h, json={"firstName": "A", "lastName": "B", "bio": "x"})
        r = client.put(PROFILE, headers=h, json={"firstName": "A", "lastName": "  ", "bio": ""})
        assert r.json()["lastName"] is None and r.json()["bio"] is None

    @pytest.mark.parametrize(
        "body",
        [
            {"firstName": "   "},
            {"firstName": ""},
            {"firstName": "x" * 101},
            {"firstName": "A", "lastName": "x" * 101},
            {"firstName": "A", "bio": "x" * 501},
        ],
    )
    def test_validation(self, client, body):
        h = signup(client, "a@example.com")
        assert client.put(PROFILE, headers=h, json=body).status_code == 422

    def test_users_are_isolated(self, client):
        a = signup(client, "a@example.com", "Ann")
        b = signup(client, "b@example.com", "Bob")
        client.put(PROFILE, headers=a, json={"firstName": "Annie", "bio": "mine"})
        assert client.get(PROFILE, headers=b).json()["bio"] is None
        assert client.get(PROFILE, headers=b).json()["firstName"] == "Bob"


@pytest.mark.integration
class TestChangePassword:
    def login(self, client, password):
        return client.post("/api/v1/auth/login", json={"email": "a@example.com", "password": password})

    def test_changes_password(self, client):
        h = signup(client, "a@example.com")
        r = client.post(CHANGE, headers=h, json={"currentPassword": "password123", "newPassword": "newpassword456"})
        assert r.status_code == 204
        assert self.login(client, "newpassword456").status_code == 200
        assert self.login(client, "password123").status_code == 401

    def test_wrong_current_password_changes_nothing(self, client):
        h = signup(client, "a@example.com")
        r = client.post(CHANGE, headers=h, json={"currentPassword": "nope", "newPassword": "newpassword456"})
        assert r.status_code == 400 and "current password" in r.json()["detail"]
        assert self.login(client, "password123").status_code == 200

    def test_new_password_must_differ(self, client):
        h = signup(client, "a@example.com")
        r = client.post(CHANGE, headers=h, json={"currentPassword": "password123", "newPassword": "password123"})
        assert r.status_code == 400

    def test_new_password_min_length(self, client):
        h = signup(client, "a@example.com")
        r = client.post(CHANGE, headers=h, json={"currentPassword": "password123", "newPassword": "short"})
        assert r.status_code == 422

    def test_requires_sign_in(self, client):
        r = client.post(CHANGE, json={"currentPassword": "a", "newPassword": "password123"})
        assert r.status_code == 401
