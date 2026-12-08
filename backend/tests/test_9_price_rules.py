"""Fuel grades (regular / midgrade / premium / diesel) and the price rules:

* only stations that publish a price for the vehicle's fuel are planned with;
* a station's price shows how old it is;
* EIA averages (or a median of nearby stations) are only a labelled fallback.

Google and EIA are faked; the pipeline runs for real.
"""

from datetime import datetime, timedelta, timezone

import pytest
import requests
from google.maps import places_v1
from google.type import money_pb2
from pydantic import ValidationError

from app.core.config import settings
from app.schemas.optimize import VehicleInput
from app.services import eia, optimizer
from tests import factories as f

FT = f.FuelType
ROUTE = f.line(307)  # ~306 mi
PERIOD = "2026-11-30"


def priced_place(pid, lat, lng, prices, age_hours=1, address=None, with_time=True):
    """A station with several fuel prices: {FuelType: $/unit}."""
    fps = []
    for fuel_type, price in prices.items():
        units = int(price)
        kw = {}
        if with_time:
            kw["update_time"] = datetime.now(timezone.utc) - timedelta(hours=age_hours)
        fps.append(
            places_v1.FuelOptions.FuelPrice(
                type_=fuel_type,
                price=money_pb2.Money(
                    currency_code="USD", units=units, nanos=round((price - units) * 1e9)
                ),
                **kw,
            )
        )
    return places_v1.Place(
        id=pid,
        display_name={"text": f"Gas {pid}"},
        formatted_address=address or f"{pid} Main St",
        location={"latitude": lat, "longitude": lng},
        fuel_options=places_v1.FuelOptions(fuel_prices=fps),
    )


def along(prices, step=20, address=None, **kw):
    return [
        priced_place(f"s{m}", *f.beside(ROUTE, m, 1), prices, address=address, **kw)
        for m in range(step, 300, step)
    ]


def vehicle(fuel="regular", mpg=25.0, tank=10.0, type_="gas"):
    return VehicleInput(type=type_, mpg=mpg, tank_gal=tank, fuel=fuel)


# ------------------------------------------------------------- fakes for EIA


class FakeEia:
    """Stands in for requests.get: {(product, area): (value, period)}."""

    def __init__(self, prices=None):
        self.prices = prices or {}
        self.calls = []
        self.status = 200
        self.body = None
        self.error = None

    def __call__(self, url, params=None, timeout=None):
        self.calls.append(params)
        if self.error:
            raise self.error
        key = (params["facets[product][]"], params["facets[duoarea][]"])
        rows = [{"period": self.prices[key][1], "value": str(self.prices[key][0])}] if key in self.prices else []
        body = self.body if self.body is not None else {"response": {"data": rows}}

        class Resp:
            status_code = self.status

            def json(_self):
                if body is ...:
                    raise ValueError("bad json")
                return body

        return Resp()

    def areas(self):
        return [c["facets[duoarea][]"] for c in self.calls]


@pytest.fixture
def fake_eia(monkeypatch):
    fake = FakeEia()
    monkeypatch.setattr(eia, "client", eia.EiaClient(fake))
    monkeypatch.setattr(settings, "eia_api_key", "TEST")
    return fake


@pytest.fixture
def one_route(fake_routes, no_delay):
    miles = f.miles(ROUTE)
    fake_routes.routes = [
        f.api_route(ROUTE, meters=round(miles * 1609.344), minutes=300, description="I-5")
    ]
    return fake_routes


class Progress:
    def __call__(self, stage, fraction):
        pass


async def run(veh, **opts):
    return await optimizer.optimize(f.request(veh, **opts), Progress())


# ---------------------------------------------------------- fuel grade prices


@pytest.mark.unit
class TestGradePrice:
    def place(self, prices, **kw):
        return priced_place("a", 35, -119, prices, **kw)

    def test_premium_uses_the_premium_price_not_regular(self):
        p = self.place({FT.REGULAR_UNLEADED: 3.5, FT.PREMIUM: 4.5})
        assert optimizer._station_from_place(p, 10, 0.5, "premium").price == 4.5
        assert optimizer._station_from_place(p, 10, 0.5, "regular").price == 3.5

    def test_premium_vehicle_skips_a_station_with_only_regular(self):
        p = self.place({FT.REGULAR_UNLEADED: 3.0})
        assert optimizer._station_from_place(p, 10, 0.5, "premium") is None

    def test_regular_vehicle_never_uses_a_premium_only_price(self):
        p = self.place({FT.PREMIUM: 4.0})
        assert optimizer._station_from_place(p, 10, 0.5, "regular") is None

    def test_midgrade_takes_the_cheaper_of_midgrade_and_premium(self):
        both = self.place({FT.MIDGRADE: 4.0, FT.PREMIUM: 4.5})
        assert optimizer._station_from_place(both, 10, 0.5, "midgrade").price == 4.0
        only_premium = self.place({FT.PREMIUM: 4.5})
        assert optimizer._station_from_place(only_premium, 10, 0.5, "midgrade").price == 4.5

    def test_diesel_takes_the_cheaper_of_diesel_and_truck_diesel(self):
        p = self.place({FT.DIESEL: 4.2, FT.TRUCK_DIESEL: 3.9, FT.REGULAR_UNLEADED: 3.0})
        assert optimizer._station_from_place(p, 10, 0.5, "diesel").price == 3.9

    def test_diesel_plus_and_gasoline_do_not_count_as_diesel(self):
        p = self.place({FT.DIESEL_PLUS: 5.0, FT.REGULAR_UNLEADED: 3.0})
        assert optimizer._station_from_place(p, 10, 0.5, "diesel") is None

    def test_a_diesel_vehicle_ignores_gasoline_stations(self):
        p = self.place({FT.REGULAR_UNLEADED: 3.0, FT.PREMIUM: 4.0})
        assert optimizer._station_from_place(p, 10, 0.5, "diesel") is None

    def test_fresh_price_reports_when_it_was_updated(self):
        s = optimizer._station_from_place(self.place({FT.REGULAR_UNLEADED: 3.5}, age_hours=3), 10, 0.5)
        assert s.source == "live"
        age = datetime.now(timezone.utc) - s.updated_at
        assert timedelta(hours=2.9) < age < timedelta(hours=3.1)

    def test_stale_price_keeps_its_age(self):
        s = optimizer._station_from_place(self.place({FT.REGULAR_UNLEADED: 3.5}, age_hours=100), 10, 0.5)
        assert s.source == "estimated" and s.updated_at is not None

    def test_price_with_no_timestamp_is_kept_as_estimated_with_unknown_age(self):
        p = self.place({FT.REGULAR_UNLEADED: 3.5}, with_time=False)
        s = optimizer._station_from_place(p, 10, 0.5)
        assert (s.price, s.source, s.updated_at) == (3.5, "estimated", None)

    @pytest.mark.parametrize("address, state", [
        ("1 Main St, Barstow, CA 92311, USA", "CA"),
        ("9 Oak Rd, Reno, NV 89501-1234, USA", "NV"),
        ("Hwy 5, Kettleman City, CA, USA", "CA"),
        ("12 Elm St", None),
        ("", None),
        (None, None),
    ])
    def test_state_from_address(self, address, state):
        assert optimizer._state_of(address) == state


@pytest.mark.unit
class TestVehicleInputFuel:
    def test_defaults_to_regular(self):
        assert VehicleInput(type="gas", mpg=25, tank_gal=10).fuel == "regular"

    @pytest.mark.parametrize("fuel", ["regular", "midgrade", "premium", "diesel"])
    def test_accepts_each_grade(self, fuel):
        assert VehicleInput(type="gas", mpg=25, tank_gal=10, fuel=fuel).fuel == fuel

    def test_rejects_unknown_fuel(self):
        with pytest.raises(ValidationError):
            VehicleInput(type="gas", mpg=25, tank_gal=10, fuel="kerosene")

    def test_camel_case_json_round_trip(self):
        v = VehicleInput.model_validate({"type": "gas", "mpg": 20, "tankGal": 30, "fuel": "diesel"})
        assert v.fuel == "diesel"


# ------------------------------------------------- unpriced stations are skipped


@pytest.mark.integration
class TestFindStationsSkipsUnpriced:
    async def test_unpriced_stations_are_left_out_but_remembered(self, fake_places):
        ca = "1 Main St, Barstow, CA 92311, USA"
        fake_places.places = [
            priced_place("has", *f.beside(ROUTE, 40, 1), {FT.PREMIUM: 4.5}, address=ca),
            priced_place("no-premium", *f.beside(ROUTE, 100, 1), {FT.REGULAR_UNLEADED: 3.0}, address=ca),
            priced_place("nothing", *f.beside(ROUTE, 160, 1), {}, address=ca),
        ]
        stations = await optimizer.find_gas_stations(f.candidate(ROUTE), fuel="premium")
        assert [s.name for s in stations] == ["Gas has"]
        assert [s.name for s in stations.unpriced] == ["Gas no-premium", "Gas nothing"]
        assert stations.states["CA"] == 3

    async def test_default_fuel_is_regular(self, fake_places):
        fake_places.places = [
            priced_place("p", *f.beside(ROUTE, 40, 1), {FT.PREMIUM: 4.5}),
            priced_place("r", *f.beside(ROUTE, 100, 1), {FT.REGULAR_UNLEADED: 3.0}),
        ]
        stations = await optimizer.find_gas_stations(f.candidate(ROUTE))
        assert [s.name for s in stations] == ["Gas r"]


# ------------------------------------------------------------------ EIA client


@pytest.mark.unit
class TestEiaClient:
    def test_without_a_key_it_makes_no_request(self, monkeypatch):
        fake = FakeEia({("EPMR", "NUS"): (3.5, PERIOD)})
        monkeypatch.setattr(settings, "eia_api_key", "")
        assert eia.EiaClient(fake).latest("regular", "CA") is None
        assert fake.calls == []

    def test_state_series_first(self, fake_eia):
        fake_eia.prices = {("EPMR", "SCA"): (4.89, PERIOD), ("EPMR", "NUS"): (3.1, PERIOD)}
        got = eia.client.latest("regular", "CA")
        assert (got.price, got.period, got.area, got.scope) == (4.89, PERIOD, "California", "state")
        assert fake_eia.areas() == ["SCA"]

    def test_falls_back_state_then_region_then_national(self, fake_eia):
        fake_eia.prices = {("EPMR", "NUS"): (3.1, PERIOD)}
        got = eia.client.latest("regular", "CA")
        assert fake_eia.areas() == ["SCA", "R50", "NUS"]
        assert (got.area, got.scope) == ("U.S.", "national")

    def test_state_without_its_own_series_uses_its_region(self, fake_eia):
        fake_eia.prices = {("EPMR", "R50"): (4.1, PERIOD)}
        got = eia.client.latest("regular", "NV")
        assert fake_eia.areas() == ["R50"]
        assert (got.area, got.scope) == ("West Coast", "region")

    def test_unknown_state_goes_straight_to_national(self, fake_eia):
        fake_eia.prices = {("EPMR", "NUS"): (3.1, PERIOD)}
        eia.client.latest("regular", None)
        assert fake_eia.areas() == ["NUS"]

    @pytest.mark.parametrize("fuel, product", [
        ("regular", "EPMR"), ("midgrade", "EPMM"), ("premium", "EPMP"), ("diesel", "EPD2D"),
    ])
    def test_each_grade_asks_for_its_own_product(self, fake_eia, fuel, product):
        fake_eia.prices = {(product, "NUS"): (3.9, PERIOD)}
        assert eia.client.latest(fuel, None).price == 3.9
        call = fake_eia.calls[0]
        assert call["facets[product][]"] == product
        assert call["frequency"] == "weekly" and call["length"] == 1
        assert call["api_key"] == "TEST"

    def test_results_are_cached(self, fake_eia):
        fake_eia.prices = {("EPMR", "NUS"): (3.1, PERIOD)}
        eia.client.latest("regular", None)
        eia.client.latest("regular", None)
        assert len(fake_eia.calls) == 1

    def test_failures_are_not_cached(self, fake_eia):
        fake_eia.prices = {("EPMR", "NUS"): (3.1, PERIOD)}
        fake_eia.status = 500
        assert eia.client.latest("regular", None) is None
        fake_eia.status = 200
        assert eia.client.latest("regular", None).price == 3.1

    @pytest.mark.parametrize("problem", ["http_error", "bad_json", "missing_keys", "junk_value"])
    def test_bad_responses_give_none_not_an_exception(self, fake_eia, problem):
        if problem == "http_error":
            fake_eia.error = requests.ConnectionError("down")
        elif problem == "bad_json":
            fake_eia.body = ...
        elif problem == "missing_keys":
            fake_eia.body = {"nope": 1}
        else:
            fake_eia.body = {"response": {"data": [{"period": PERIOD, "value": "n/a"}]}}
        assert eia.client.latest("regular", None) is None

    def test_an_implausible_price_is_skipped_for_the_next_area(self, fake_eia):
        fake_eia.prices = {("EPMR", "SCA"): (0.5, PERIOD), ("EPMR", "R50"): (4.2, PERIOD)}
        assert eia.client.latest("regular", "CA").area == "West Coast"


# ------------------------------------------------------------ reference price


@pytest.mark.unit
class TestReferencePrice:
    def stations(self, prices, states=None):
        from collections import Counter

        return optimizer.StationList([f.station(10 * (i + 1), price=p) for i, p in enumerate(prices)],
                                     states=Counter(states or {}))

    async def test_median_of_enough_stations_without_asking_eia(self, fake_eia):
        ref = await optimizer.reference_price("regular", self.stations([3.0, 3.4, 5.0]))
        assert (ref.price, ref.basis) == (3.4, "station_median")
        assert "3 nearby stations" in ref.detail
        assert fake_eia.calls == []

    async def test_too_few_stations_use_the_eia_average_for_the_route_state(self, fake_eia):
        fake_eia.prices = {("EPMR", "SCA"): (4.89, PERIOD)}
        ref = await optimizer.reference_price("regular", self.stations([3.0], {"CA": 4}))
        assert (ref.price, ref.basis) == (4.89, "eia")
        assert f"California average (EIA, week of {PERIOD})" == ref.detail

    async def test_few_stations_and_no_eia_use_what_there_is(self, monkeypatch):
        monkeypatch.setattr(settings, "eia_api_key", "")
        ref = await optimizer.reference_price("regular", self.stations([3.0, 3.2]))
        assert (ref.price, ref.basis) == (3.1, "station_median")

    async def test_nothing_to_go_on_gives_none(self, monkeypatch):
        monkeypatch.setattr(settings, "eia_api_key", "")
        assert await optimizer.reference_price("regular", self.stations([])) is None


# --------------------------------------------------------------- the pipeline


@pytest.mark.integration
class TestPipelineFuelGrades:
    async def test_premium_vehicle_pays_premium_prices(self, one_route, fake_places):
        fake_places.places = along({FT.REGULAR_UNLEADED: 3.0, FT.PREMIUM: 4.5})
        result = await run(vehicle("premium"))
        stops = result.routes[0].stops
        assert stops and {s.price for s in stops} == {4.5}
        assert all(s.price_source == "live" and s.price_updated_at for s in stops)

    async def test_same_stations_cost_less_for_a_regular_vehicle(self, one_route, fake_places):
        fake_places.places = along({FT.REGULAR_UNLEADED: 3.0, FT.PREMIUM: 4.5})
        regular = (await run(vehicle("regular"))).routes[0].cost.energy
        premium = (await run(vehicle("premium"))).routes[0].cost.energy
        assert premium == pytest.approx(regular * 4.5 / 3.0, rel=0.01)

    async def test_diesel_vehicle_pays_diesel_prices(self, one_route, fake_places):
        fake_places.places = along({FT.REGULAR_UNLEADED: 3.0, FT.DIESEL: 4.2})
        stops = (await run(vehicle("diesel"))).routes[0].stops
        assert stops and {s.price for s in stops} == {4.2}

    async def test_stations_without_the_vehicles_fuel_are_never_stopped_at(self, one_route, fake_places):
        regular_only = [priced_place(f"r{m}", *f.beside(ROUTE, m, 1), {FT.REGULAR_UNLEADED: 2.5})
                        for m in range(20, 300, 20)]
        premium = [priced_place(f"p{m}", *f.beside(ROUTE, m, 1), {FT.PREMIUM: 4.9}) for m in (110, 200)]
        fake_places.places = regular_only + premium
        stops = (await run(vehicle("premium"))).routes[0].stops
        assert stops and all(s.name.startswith("Gas p") for s in stops)

    async def test_a_normal_trip_carries_no_price_note(self, one_route, fake_places):
        fake_places.places = along({FT.REGULAR_UNLEADED: 3.5})
        assert (await run(vehicle())).routes[0].price_note is None


@pytest.mark.integration
class TestPipelineFallbackPrices:
    BIG_TANK = dict(mpg=25.0, tank=20.0)  # 500 mi range: no stop needed

    async def test_no_stop_trip_uses_the_median_of_nearby_stations(self, one_route, fake_places):
        fake_places.places = [
            priced_place(f"s{i}", *f.beside(ROUTE, 30 + 40 * i, 1), {FT.REGULAR_UNLEADED: p})
            for i, p in enumerate([3.0, 3.4, 5.0])
        ]
        r = (await run(vehicle(**self.BIG_TANK))).routes[0]
        assert r.stops == []
        assert r.cost.energy == pytest.approx(f.miles(ROUTE) / 25 * 3.4, abs=0.01)
        assert "median of 3 nearby stations" in r.price_note and "$3.40/gal" in r.price_note

    async def test_no_stop_trip_with_no_prices_uses_the_regional_eia_average(
        self, one_route, fake_places, fake_eia
    ):
        fake_places.places = along({}, step=60, address="1 Main St, Barstow, CA 92311, USA")
        fake_eia.prices = {("EPMR", "SCA"): (4.89, PERIOD)}
        r = (await run(vehicle(**self.BIG_TANK))).routes[0]
        assert r.cost.energy == pytest.approx(f.miles(ROUTE) / 25 * 4.89, abs=0.01)
        assert f"California average (EIA, week of {PERIOD})" in r.price_note

    async def test_premium_no_stop_trip_asks_eia_for_premium(self, one_route, fake_places, fake_eia):
        fake_eia.prices = {("EPMP", "NUS"): (4.7, PERIOD), ("EPMR", "NUS"): (3.2, PERIOD)}
        r = (await run(vehicle("premium", **self.BIG_TANK))).routes[0]
        assert r.cost.energy == pytest.approx(f.miles(ROUTE) / 25 * 4.7, abs=0.01)
        assert "U.S. average" in r.price_note

    async def test_no_prices_and_no_eia_is_an_error_not_a_guess(
        self, one_route, fake_places, monkeypatch
    ):
        monkeypatch.setattr(settings, "eia_api_key", "")
        with pytest.raises(optimizer.OptimizationError) as err:
            await run(vehicle(**self.BIG_TANK))
        assert err.value.code == "no_price_data"

    async def test_unpriced_stations_rescue_an_otherwise_impossible_route(
        self, one_route, fake_places, fake_eia
    ):
        fake_places.places = along({}, address="1 Main St, Barstow, CA 92311, USA")
        fake_eia.prices = {("EPMR", "SCA"): (4.0, PERIOD)}
        r = (await run(vehicle())).routes[0]
        assert r.stops and {s.price for s in r.stops} == {4.0}
        assert {s.price_source for s in r.stops} == {"estimated"}
        assert all(s.price_updated_at is None for s in r.stops)
        assert "don't list a regular price" in r.price_note
        assert "$4.00/gal" in r.price_note and "California average" in r.price_note

    async def test_without_any_reference_price_the_route_stays_infeasible(
        self, one_route, fake_places, monkeypatch
    ):
        monkeypatch.setattr(settings, "eia_api_key", "")
        fake_places.places = along({})
        with pytest.raises(optimizer.OptimizationError) as err:
            await run(vehicle())
        assert err.value.code == "no_feasible_route"

    async def test_priced_stations_are_preferred_and_leave_no_estimate_note(
        self, one_route, fake_places, fake_eia
    ):
        fake_places.places = along({FT.REGULAR_UNLEADED: 3.5}) + [
            priced_place("ghost", *f.beside(ROUTE, 150, 1), {})
        ]
        fake_eia.prices = {("EPMR", "NUS"): (9.0, PERIOD)}
        r = (await run(vehicle())).routes[0]
        assert r.price_note is None and {s.price for s in r.stops} == {3.5}
        assert fake_eia.calls == []


@pytest.mark.integration
class TestPipelineEvUnchanged:
    async def test_ev_no_stop_trip_is_flagged_as_a_typical_rate(self, one_route, fake_nrel):
        ev = VehicleInput(type="ev", range_mi=500, battery_kwh=100)
        r = (await run(ev)).routes[0]
        assert r.stops == []
        assert r.cost.energy == optimizer.derive_energy_cost(r.distance_mi, ev)
        assert "typical $0.42/kWh" in r.price_note

    async def test_ev_with_chargers_has_no_note(self, one_route, fake_nrel):
        fake_nrel.stations = [
            f.nrel_station(f"c{m}", *f.beside(ROUTE, m, 1), "$0.45/kWh") for m in range(40, 300, 40)
        ]
        r = (await run(VehicleInput(type="ev", range_mi=200, battery_kwh=60))).routes[0]
        assert r.stops and r.price_note is None
