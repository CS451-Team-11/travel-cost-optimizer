"""AI stop recommendations: the search tool, the agent loop, and the HTTP job API.

Claude and Google Places are faked (`fake_claude`, `fake_places`); the replies the
fake model gives are scripted per test, so these check how the backend drives
the agent and guards its output, not the model's taste.
"""

import json

import anthropic
import httpx2
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.schemas.recommend import FuelStopInput, RecommendRequest
from app.services import recommender
from app.services.geo import encode_polyline
from app.services.recommender import RecommendationError
from tests import factories as f

ROUTE = f.line(307)  # ~306 mi, one vertex a mile
DISTANCE = round(f.miles(ROUTE), 1)


def rec_request(**kw) -> RecommendRequest:
    return RecommendRequest(
        polyline=encode_polyline(ROUTE),
        distance_mi=DISTANCE,
        duration_min=kw.pop("duration_min", 300),
        origin_label="Los Angeles, CA",
        destination_label="San Francisco, CA",
        passengers=2,
        fuel_stops=kw.pop("fuel_stops", [FuelStopInput(name="Gas p140", mile_marker=140)]),
        categories=kw.pop("categories", ["scenic", "parks"]),
        **kw,
    )


@pytest.fixture
def places(fake_places):
    fake_places.places = [
        f.attraction("view50", *f.beside(ROUTE, 50, 2), name="Canyon Overlook", rating=4.8, reviews=5000),
        f.attraction("museum60", *f.beside(ROUTE, 60, 1), name="Small Museum", rating=4.1, reviews=40),
        f.attraction("park150", *f.beside(ROUTE, 150, 5), name="Oak Park", kind="Park"),
        f.attraction("far100", *f.beside(ROUTE, 100, 40), name="Too Far Away"),
    ]
    return fake_places


class Progress:
    def __init__(self):
        self.calls: list[float] = []

    def __call__(self, fraction: float):
        self.calls.append(fraction)


# ------------------------------------------------------------- search tool


@pytest.mark.unit
class TestSearchAlongRoute:
    async def test_returns_places_with_computed_mile_detour_and_hours(self, places):
        run = recommender._Run(rec_request())
        out = json.loads(await run.search("scenic", 0, 120))

        by_id = {r["place_id"]: r for r in out["results"]}
        assert set(by_id) == {"view50", "museum60"}
        view = by_id["view50"]
        assert view["mile"] == pytest.approx(50, abs=1)
        assert view["detour_mi"] == pytest.approx(4, abs=0.3)  # 2 mi off, round trip
        assert view["hours_in"] == pytest.approx(50 * 300 / 60 / DISTANCE, abs=0.1)
        assert view["rating"] == pytest.approx(4.8)
        assert view["reviews"] == 5000
        assert [r["mile"] for r in out["results"]] == sorted(r["mile"] for r in out["results"])

    async def test_only_searches_inside_the_stretch(self, places):
        run = recommender._Run(rec_request())
        out = json.loads(await run.search("parks", 120, 200))
        assert [r["place_id"] for r in out["results"]] == ["park150"]

    async def test_places_far_from_the_route_are_never_returned(self, places):
        run = recommender._Run(rec_request())
        out = json.loads(await run.search("scenic", 0, 150))
        assert "far100" not in {r["place_id"] for r in out["results"]}

    async def test_searches_one_circle_per_25_miles_with_category_types(self, places):
        run = recommender._Run(rec_request())
        await run.search("parks", 0, 100)

        assert len(places.calls) == 4
        request, metadata = places.calls[0]
        assert list(request.included_types) == recommender.PLACE_TYPES["parks"]
        assert "places.rating" in dict(metadata)["x-goog-fieldmask"]

    async def test_long_stretch_is_capped_and_says_so(self, places):
        run = recommender._Run(rec_request())
        out = json.loads(await run.search("scenic", 0, 300))
        assert out["searched_miles"] == [0, recommender.MAX_STRETCH_MI]
        assert "search the rest separately" in out["note"]

    async def test_repeat_search_is_served_from_cache(self, places):
        run = recommender._Run(rec_request())
        await run.search("scenic", 0, 50)
        calls = len(places.calls)
        await run.search("scenic", 0, 50)
        assert len(places.calls) == calls

    async def test_category_the_traveler_didnt_ask_for_is_rejected(self, places):
        run = recommender._Run(rec_request(categories=["scenic"]))
        result = await run.run_tool(
            f.tool_call("search_along_route", "t1", category="overnight", from_mile=0, to_mile=50)
        )
        assert result["is_error"] is True
        assert "didn't ask for 'overnight'" in result["content"]

    async def test_places_outage_goes_back_to_the_model_as_a_tool_error(self, fake_places):
        fake_places.error = f.api_error("quota exceeded")
        run = recommender._Run(rec_request())
        result = await run.run_tool(
            f.tool_call("search_along_route", "t1", category="scenic", from_mile=0, to_mile=50)
        )
        assert result["is_error"] is True
        assert "Places search failed" in result["content"]


# ------------------------------------------------------------- agent loop

SEARCH_TURN = f.reply(
    f.tool_call("search_along_route", "s1", category="scenic", from_mile=0, to_mile=120),
    f.tool_call("search_along_route", "s2", category="parks", from_mile=120, to_mile=200),
)


def submit(*stops, summary="A relaxed day with two good breaks.", call_id="done"):
    return f.reply(
        f.tool_call(
            "submit_recommendations",
            call_id,
            summary=summary,
            stops=[{"place_id": pid, "reason": reason} for pid, reason in stops],
        )
    )


@pytest.mark.unit
class TestRecommendLoop:
    async def test_searches_then_returns_validated_recommendations(self, places, fake_claude):
        fake_claude.replies = [
            SEARCH_TURN,
            submit(("park150", "Shady lunch spot next to your fuel stop."), ("view50", "Big views.")),
        ]
        progress = Progress()

        result = await recommender.recommend(rec_request(), progress)

        assert result.summary == "A relaxed day with two good breaks."
        assert [r.id for r in result.recommendations] == ["view50", "park150"]  # by mile
        park = result.recommendations[1]
        assert park.name == "Oak Park"
        assert park.category == "parks"
        assert park.reason == "Shady lunch spot next to your fuel stop."
        assert park.mile_marker == pytest.approx(150, abs=1)
        assert park.detour_mi == pytest.approx(10, abs=0.5)
        assert progress.calls == sorted(progress.calls)

    async def test_both_search_results_go_back_in_one_message(self, places, fake_claude):
        fake_claude.replies = [SEARCH_TURN, submit(("view50", "Views."))]
        await recommender.recommend(rec_request(), Progress())

        second = fake_claude.calls[1]["messages"]
        assert second[-2]["role"] == "assistant"
        results = second[-1]["content"]
        assert [r["tool_use_id"] for r in results] == ["s1", "s2"]
        assert all(not r.get("is_error") for r in results)

    async def test_request_uses_sonnet_strict_tools_and_trip_context(self, places, fake_claude):
        fake_claude.replies = [SEARCH_TURN, submit(("view50", "Views."))]
        await recommender.recommend(rec_request(note="We have a dog"), Progress())

        call = fake_claude.calls[0]
        assert call["model"] == "claude-sonnet-5-5"
        assert call["thinking"] == {"type": "adaptive"}
        assert all(t["strict"] for t in call["tools"])
        prompt = call["messages"][0]["content"]
        assert "Los Angeles, CA to San Francisco, CA" in prompt
        assert "mile 140" in prompt
        assert "scenic spots and attractions, parks and rest stops" in prompt
        assert '"We have a dog"' in prompt

    async def test_made_up_place_is_rejected_and_the_model_can_correct_it(
        self, places, fake_claude
    ):
        fake_claude.replies = [
            SEARCH_TURN,
            submit(("invented123", "Sounds nice."), call_id="bad"),
            submit(("view50", "Big views."), call_id="good"),
        ]

        result = await recommender.recommend(rec_request(), Progress())

        assert [r.id for r in result.recommendations] == ["view50"]
        rejection = fake_claude.calls[2]["messages"][-1]["content"][0]
        assert rejection["tool_use_id"] == "bad"
        assert rejection["is_error"] is True
        assert "invented123" in rejection["content"]

    async def test_too_many_stops_are_rejected(self, places, fake_claude):
        many = [("view50", "x")] * (recommender.MAX_RECOMMENDATIONS + 1)
        fake_claude.replies = [SEARCH_TURN, submit(*many, call_id="bad"), submit(("view50", "x"))]
        await recommender.recommend(rec_request(), Progress())
        assert "at most" in fake_claude.calls[2]["messages"][-1]["content"][0]["content"]

    async def test_answer_without_tools_is_nudged_to_submit(self, places, fake_claude):
        fake_claude.replies = [
            SEARCH_TURN,
            f.reply(f.text("Here are my thoughts...")),
            submit(("view50", "Views.")),
        ]
        result = await recommender.recommend(rec_request(), Progress())

        assert len(result.recommendations) == 1
        assert "submit_recommendations" in fake_claude.calls[2]["messages"][-1]["content"]

    async def test_gives_up_after_the_turn_limit(self, places, fake_claude):
        fake_claude.replies = [SEARCH_TURN] * recommender.MAX_TURNS

        with pytest.raises(RecommendationError) as err:
            await recommender.recommend(rec_request(), Progress())

        assert err.value.code == "no_recommendations"
        assert len(fake_claude.calls) == recommender.MAX_TURNS
        last_results = fake_claude.calls[-1]["messages"][-1]["content"]
        assert "last turn" in last_results[-1]["text"]

    async def test_refusal_fails_cleanly(self, places, fake_claude):
        fake_claude.replies = [f.reply(stop_reason="refusal")]
        with pytest.raises(RecommendationError) as err:
            await recommender.recommend(rec_request(), Progress())
        assert err.value.code == "upstream_error"

    async def test_claude_outage_is_an_upstream_error(self, places, fake_claude):
        fake_claude.error = anthropic.APIConnectionError(
            request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
        )
        with pytest.raises(RecommendationError) as err:
            await recommender.recommend(rec_request(), Progress())
        assert err.value.code == "upstream_error"


# ------------------------------------------------------------- HTTP API

BODY = {
    "polyline": encode_polyline(ROUTE),
    "distanceMi": DISTANCE,
    "durationMin": 300,
    "originLabel": "Los Angeles, CA",
    "destinationLabel": "San Francisco, CA",
    "passengers": 2,
    "fuelStops": [{"name": "Gas p140", "mileMarker": 140}],
    "categories": ["scenic", "parks"],
    "note": "",
}


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")
    with TestClient(app) as client:
        yield client


@pytest.mark.integration
class TestRecommendationApi:
    def test_job_completes_with_a_camel_cased_result(self, api, places, fake_claude):
        fake_claude.replies = [SEARCH_TURN, submit(("view50", "Big views."))]

        resp = api.post("/api/v1/recommendations", json=BODY)
        assert resp.status_code == 202
        job = api.get(resp.headers["Location"]).json()

        assert job["status"] == "succeeded"
        assert job["progress"] == 1
        rec = job["result"]["recommendations"][0]
        assert rec["id"] == "view50"
        assert {"mileMarker", "hoursIn", "detourMin", "userRatingCount"} <= rec.keys()

    def test_failure_is_reported_with_a_code(self, api, places, fake_claude):
        fake_claude.replies = [f.reply(stop_reason="refusal")]
        resp = api.post("/api/v1/recommendations", json=BODY)
        job = api.get(resp.headers["Location"]).json()
        assert job["status"] == "failed"
        assert job["error"]["code"] == "upstream_error"

    def test_without_an_api_key_the_feature_is_unavailable(self, api, monkeypatch):
        monkeypatch.setattr(settings, "anthropic_api_key", "")
        assert api.post("/api/v1/recommendations", json=BODY).status_code == 503

    def test_at_least_one_category_is_required(self, api):
        resp = api.post("/api/v1/recommendations", json={**BODY, "categories": []})
        assert resp.status_code == 422

    def test_unknown_category_is_rejected(self, api):
        resp = api.post("/api/v1/recommendations", json={**BODY, "categories": ["food"]})
        assert resp.status_code == 422

    def test_unknown_job_is_404(self, api):
        assert api.get("/api/v1/recommendations/nope").status_code == 404
