"""User-chosen waypoints and the adjustable detour budget."""

import pytest
from pydantic import ValidationError

from app.schemas.optimize import Coordinate, OptimizeOptions, OptimizeRequest
from app.services import optimizer
from tests import factories as f

DENSE = f.line(307)
ORIGIN = Coordinate(lat=34.05, lng=-118.25)
DEST = Coordinate(lat=37.77, lng=-122.42)
VIA = Coordinate(lat=36.0, lng=-120.0)


@pytest.mark.unit
class TestSchema:
    def test_defaults_keep_existing_behaviour(self):
        req = f.request()
        assert req.waypoints == []
        assert req.options.max_detour_mi == 8

    @pytest.mark.parametrize("bad", [0, 0.5, 21, -3])
    def test_detour_must_be_between_1_and_20(self, bad):
        with pytest.raises(ValidationError):
            OptimizeOptions(max_detour_mi=bad)

    def test_at_most_five_waypoints(self):
        with pytest.raises(ValidationError):
            OptimizeRequest(
                origin=ORIGIN,
                destination=DEST,
                vehicle=f.gas_vehicle(),
                waypoints=[VIA] * 6,
            )

    def test_camel_case_on_the_wire(self):
        req = OptimizeRequest.model_validate(
            {
                "origin": {"lat": 34, "lng": -118},
                "destination": {"lat": 37, "lng": -122},
                "vehicle": {"type": "gas", "mpg": 25, "tankGal": 10},
                "waypoints": [{"lat": 36, "lng": -120}],
                "options": {"maxDetourMi": 12},
            }
        )
        assert req.options.max_detour_mi == 12 and len(req.waypoints) == 1


@pytest.mark.unit
class TestWaypointsInRouting:
    async def test_without_waypoints_alternatives_are_requested(self, fake_routes):
        await optimizer.get_routes(ORIGIN, DEST)
        request, _ = fake_routes.calls[-1]
        assert request.compute_alternative_routes is True
        assert len(request.intermediates) == 0

    async def test_waypoints_are_sent_in_order_and_alternatives_are_off(self, fake_routes):
        second = Coordinate(lat=35.0, lng=-119.0)
        await optimizer.get_routes(ORIGIN, DEST, [VIA, second])
        request, _ = fake_routes.calls[-1]
        assert request.compute_alternative_routes is False
        got = [(w.location.lat_lng.latitude, w.location.lat_lng.longitude) for w in request.intermediates]
        assert got == [(36.0, -120.0), (35.0, -119.0)]

    async def test_generate_candidates_passes_the_request_waypoints(self, fake_routes):
        req = OptimizeRequest(
            origin=ORIGIN, destination=DEST, vehicle=f.gas_vehicle(), waypoints=[VIA]
        )
        await optimizer.generate_candidate_routes(req)
        assert len(fake_routes.calls[-1][0].intermediates) == 1


@pytest.mark.unit
class TestDetourBudget:
    def test_default_budget_keeps_the_original_radius(self):
        assert optimizer.station_radius_mi(optimizer.MAX_DETOUR_MI) == optimizer.STATION_RADIUS_MI
        assert optimizer.station_radius_mi(3) == optimizer.STATION_RADIUS_MI

    def test_bigger_budget_widens_the_circles_enough_to_leave_no_gap(self):
        budget = 20
        radius = optimizer.station_radius_mi(budget)
        worst_gap = ((optimizer.STATION_SAMPLE_MI / 2) ** 2 + (budget / 2) ** 2) ** 0.5
        assert radius > optimizer.STATION_RADIUS_MI
        assert radius >= worst_gap

    async def test_gas_search_uses_the_wider_radius_and_does_not_reuse_a_narrow_cache(self, fake_places):
        await optimizer.find_gas_stations(f.candidate(DENSE))
        narrow = fake_places.calls[0][0].location_restriction.circle.radius
        n_calls = len(fake_places.calls)

        await optimizer.find_gas_stations(f.candidate(DENSE), 20)
        wide = fake_places.calls[n_calls][0].location_restriction.circle.radius
        assert wide > narrow  # not served from the 8-mile cache

    async def test_gas_stations_beyond_the_budget_are_dropped(self, fake_places):
        # 3.5 mi off the road = 7 mi round trip
        fake_places.places = [f.place("far", *f.beside(DENSE, 100, 3.5))]
        assert len(await optimizer.find_gas_stations(f.candidate(DENSE), 8)) == 1
        optimizer._clear_places_state()
        assert await optimizer.find_gas_stations(f.candidate(DENSE), 5) == []

    async def test_a_larger_budget_finds_farther_stations(self, fake_places):
        # 7 mi off the road = 14 mi round trip: only reachable with a bigger budget
        fake_places.places = [f.place("far", *f.beside(DENSE, 100, 7))]
        assert await optimizer.find_gas_stations(f.candidate(DENSE), 8) == []
        optimizer._clear_places_state()
        assert len(await optimizer.find_gas_stations(f.candidate(DENSE), 16)) == 1

    async def test_ev_search_distance_follows_the_budget(self, fake_nrel):
        await optimizer.find_ev_stations(f.candidate(DENSE), 12)
        (call,) = fake_nrel.calls
        assert call["data"]["distance"] == 6

    async def test_pipeline_passes_the_request_budget_to_station_search(self, fake_nrel):
        req = f.request(vehicle=f.ev_vehicle(), max_detour_mi=14)
        await optimizer.find_corridor_stations(req, f.candidate(DENSE))
        assert fake_nrel.calls[-1]["data"]["distance"] == 7
