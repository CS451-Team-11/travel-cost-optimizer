"""Auth, trips, join codes and split API against an in-memory SQLite database."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.session import get_db
from app.main import app

PLAN = {
    "name": "LA to Las Vegas",
    "selectedRouteId": "route-fastest",
    "routes": [
        {"id": "route-fastest", "totalCost": 90.0},
        {"id": "route-cheapest", "totalCost": 60.0},
    ],
}


@pytest.fixture
def client():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False)

    def override():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def signup(client, email, name="Sam"):
    r = client.post(
        "/api/v1/auth/register", json={"email": email, "password": "password123", "name": name}
    )
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['accessToken']}"}


@pytest.mark.integration
class TestAuth:
    def test_register_login_me(self, client):
        h = signup(client, "A@Example.com", "Alex")
        assert client.get("/api/v1/auth/me", headers=h).json()["name"] == "Alex"
        r = client.post("/api/v1/auth/login", json={"email": "a@example.com", "password": "password123"})
        assert r.status_code == 200 and r.json()["user"]["email"] == "a@example.com"

    def test_duplicate_email_and_bad_password(self, client):
        signup(client, "a@example.com")
        dup = client.post(
            "/api/v1/auth/register",
            json={"email": "a@example.com", "password": "password123", "name": "X"},
        )
        assert dup.status_code == 409
        bad = client.post("/api/v1/auth/login", json={"email": "a@example.com", "password": "nope"})
        assert bad.status_code == 401

    def test_trips_require_auth(self, client):
        assert client.get("/api/v1/trips").status_code == 401


@pytest.mark.integration
class TestTripsAndSplit:
    def make_trip(self, client, headers):
        r = client.post("/api/v1/trips", json={"plan": PLAN}, headers=headers)
        assert r.status_code == 201, r.text
        return r.json()

    def test_create_and_list_only_own(self, client):
        a, b = signup(client, "a@x.com"), signup(client, "b@x.com")
        trip = self.make_trip(client, a)
        assert trip["isOwner"] and trip["joinCode"]
        assert len(client.get("/api/v1/trips", headers=a).json()) == 1
        assert client.get("/api/v1/trips", headers=b).json() == []
        assert client.get(f"/api/v1/trips/{trip['id']}", headers=b).status_code == 404

    def test_rejects_plan_without_routes(self, client):
        a = signup(client, "a@x.com")
        r = client.post("/api/v1/trips", json={"plan": {"name": "x", "routes": []}}, headers=a)
        assert r.status_code == 422

    def test_join_with_code_then_split_and_pay(self, client):
        a, b, c = (signup(client, f"{n}@x.com", n) for n in "abc")
        trip = self.make_trip(client, a)
        code = trip["joinCode"]

        joined = client.post("/api/v1/trips/join", json={"code": code.lower()}, headers=b)
        assert joined.status_code == 200 and joined.json()["joinCode"] is None
        client.post("/api/v1/trips/join", json={"code": code}, headers=c)
        # joining twice is harmless
        assert client.post("/api/v1/trips/join", json={"code": code}, headers=b).status_code == 200

        split = client.get(f"/api/v1/trips/{trip['id']}/split", headers=b).json()
        assert split["totalCents"] == 9000 and len(split["members"]) == 3
        assert all(m["shareCents"] == 3000 for m in split["members"])
        assert len(split["transfers"]) == 2

        paid = client.post(f"/api/v1/trips/{trip['id']}/payments", json={}, headers=b)
        assert paid.status_code == 201
        by_name = {m["name"]: m for m in paid.json()["members"]}
        assert by_name["b"]["owedCents"] == 0 and by_name["c"]["owedCents"] == 3000
        # nothing left for b to pay
        assert client.post(f"/api/v1/trips/{trip['id']}/payments", json={}, headers=b).status_code == 400

    def test_owner_cannot_join_own_trip_and_bad_code(self, client):
        a = signup(client, "a@x.com")
        trip = self.make_trip(client, a)
        assert client.post("/api/v1/trips/join", json={"code": trip["joinCode"]}, headers=a).status_code == 400
        assert client.post("/api/v1/trips/join", json={"code": "ZZZZZZ"}, headers=a).status_code == 404

    def test_member_cannot_pay_for_someone_else(self, client):
        a, b, c = (signup(client, f"{n}@x.com", n) for n in "abc")
        trip = self.make_trip(client, a)
        for h in (b, c):
            client.post("/api/v1/trips/join", json={"code": trip["joinCode"]}, headers=h)
        members = client.get(f"/api/v1/trips/{trip['id']}", headers=a).json()["members"]
        c_id = next(m["userId"] for m in members if m["name"] == "c")
        r = client.post(f"/api/v1/trips/{trip['id']}/payments", json={"userId": c_id}, headers=b)
        assert r.status_code == 403
        # but the driver can record it
        assert client.post(f"/api/v1/trips/{trip['id']}/payments", json={"userId": c_id}, headers=a).status_code == 201

    def test_trip_full_and_code_regeneration(self, client):
        a = signup(client, "a@x.com")
        trip = self.make_trip(client, a)
        for i in range(4):
            h = signup(client, f"p{i}@x.com")
            assert client.post("/api/v1/trips/join", json={"code": trip["joinCode"]}, headers=h).status_code == 200
        late = signup(client, "late@x.com")
        assert client.post("/api/v1/trips/join", json={"code": trip["joinCode"]}, headers=late).status_code == 400

        new = client.post(f"/api/v1/trips/{trip['id']}/join-code", headers=a).json()["joinCode"]
        assert new != trip["joinCode"]
        assert client.post("/api/v1/trips/join", json={"code": trip["joinCode"]}, headers=late).status_code == 404

    def test_only_owner_deletes(self, client):
        a, b = signup(client, "a@x.com"), signup(client, "b@x.com")
        trip = self.make_trip(client, a)
        client.post("/api/v1/trips/join", json={"code": trip["joinCode"]}, headers=b)
        assert client.delete(f"/api/v1/trips/{trip['id']}", headers=b).status_code == 403
        assert client.delete(f"/api/v1/trips/{trip['id']}", headers=a).status_code == 204
