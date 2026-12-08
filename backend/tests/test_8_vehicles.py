"""fueleconomy.gov vehicle data: parsing, caching, and the /vehicles API.

No network: the HTTP layer is a fake that returns canned JSON in the shapes the
web services use (including the single-item and empty-menu quirks).
"""

import pytest
import requests
from fastapi.testclient import TestClient

from app.main import app
from app.services import fueleconomy
from app.services.fueleconomy import (
    FuelEconomyClient,
    FuelEconomyError,
    get_client,
    normalize_vehicle,
    suggest_tank_gal,
)


class FakeResponse:
    def __init__(self, payload=None, status=200, raw=None):
        self.status_code = status
        self._payload = payload
        self.content = raw if raw is not None else (b"{}" if payload is not None else b"")

    def json(self):
        if self._payload is ...:
            raise ValueError("bad json")
        return self._payload


class FakeHttp:
    """Maps URL suffix -> FakeResponse and counts calls."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def __call__(self, url, params=None, headers=None, timeout=None):
        self.calls.append((url, params))
        for suffix, resp in self.routes.items():
            if url.endswith(suffix):
                if isinstance(resp, Exception):
                    raise resp
                return resp
        return FakeResponse(status=404)


CAMRY = {
    "id": 47000, "year": 2023, "make": "Toyota", "model": "Camry",
    "fuelType1": "Regular Gasoline", "atvType": None, "comb08": 32,
    "VClass": "Midsize Cars", "cylinders": 4, "displ": 2.5,
    "trany": "Automatic (S8)", "drive": "Front-Wheel Drive",
}
PRIUS = {**CAMRY, "id": 47001, "model": "Prius", "atvType": "Hybrid",
         "comb08": 57, "VClass": "Midsize Cars"}
PRIME = {**PRIUS, "id": 47002, "atvType": "Plug-in Hybrid"}
MODEL3 = {
    "id": 47100, "year": 2023, "make": "Tesla", "model": "Model 3",
    "fuelType1": "Electricity", "atvType": "EV", "comb08": 132,
    "range": 341, "combE": 26.0, "VClass": "Midsize Cars",
}
F150 = {**CAMRY, "id": 47200, "model": "F150 Pickup 2WD", "comb08": 20,
        "VClass": "Standard Pickup Trucks"}
DIESEL = {**CAMRY, "id": 47300, "fuelType1": "Diesel", "comb08": 28}


# ------------------------------------------------------------ normalization


@pytest.mark.unit
class TestNormalize:
    def test_gas_needs_tank_and_gets_class_suggestion(self):
        v = normalize_vehicle(CAMRY)
        assert (v.type, v.mpg, v.supported) == ("gas", 32, True)
        assert v.tank_gal is None and v.needs_tank_size
        assert v.suggested_tank_gal == 16.0
        assert "2.5 L" in v.description

    def test_pickup_gets_bigger_tank_suggestion(self):
        assert normalize_vehicle(F150).suggested_tank_gal == 26.0

    def test_hybrid(self):
        v = normalize_vehicle(PRIUS)
        assert (v.type, v.mpg) == ("hybrid", 57)
        assert v.warnings == []

    def test_plug_in_hybrid_is_hybrid_with_warning(self):
        v = normalize_vehicle(PRIME)
        assert v.type == "hybrid"
        assert any("gasoline only" in w for w in v.warnings)

    def test_ev_derives_battery_from_range_and_efficiency(self):
        v = normalize_vehicle(MODEL3)
        assert (v.type, v.range_mi) == ("ev", 341)
        assert v.battery_kwh == pytest.approx(88.7, abs=0.05)  # 341 * 26 / 100
        assert v.battery_kwh_derived and not v.needs_tank_size
        assert v.mpg is None  # MPGe must not leak in as MPG

    def test_ev_missing_range_is_unsupported_not_guessed(self):
        v = normalize_vehicle({**MODEL3, "range": 0})
        assert not v.supported and v.type is None and v.range_mi is None

    def test_diesel_is_supported_and_priced_as_diesel(self):
        v = normalize_vehicle(DIESEL)
        assert (v.supported, v.type, v.fuel, v.mpg) == (True, "gas", "diesel", 28)
        assert v.needs_tank_size

    def test_unsupported_fuels_still_give_a_reason(self):
        v = normalize_vehicle({**CAMRY, "fuelType1": "Hydrogen"})
        assert not v.supported and v.mpg is None and "Hydrogen" in v.warnings[0]

    def test_premium_is_priced_as_premium_with_a_note(self):
        v = normalize_vehicle({**CAMRY, "fuelType1": "Premium Gasoline"})
        assert v.supported and v.fuel == "premium"
        assert any("premium" in w for w in v.warnings)

    @pytest.mark.parametrize("raw_fuel, grade", [
        ("Regular Gasoline", "regular"), ("Midgrade Gasoline", "midgrade"),
    ])
    def test_gasoline_grades(self, raw_fuel, grade):
        assert normalize_vehicle({**CAMRY, "fuelType1": raw_fuel}).fuel == grade

    def test_ev_has_no_fuel_grade(self):
        assert normalize_vehicle(MODEL3).fuel is None

    @pytest.mark.parametrize("mpg", [0, None, 400])
    def test_implausible_mpg_is_rejected(self, mpg):
        assert not normalize_vehicle({**CAMRY, "comb08": mpg}).supported

    @pytest.mark.parametrize("vclass, gal", [
        ("Subcompact Cars", 13.0), ("Compact Cars", 14.0),
        ("Standard Sport Utility Vehicle 4WD", 21.0),
        ("Minivan - 2WD", 20.0), (None, 16.0), ("Something New", 16.0),
    ])
    def test_tank_suggestion_ordering(self, vclass, gal):
        assert suggest_tank_gal(vclass) == gal


# ------------------------------------------------------------------ client


@pytest.mark.unit
class TestFuelEconomyClient:
    def test_menu_parses_list_single_and_empty(self):
        http = FakeHttp({
            "menu/year": FakeResponse({"menuItem": [
                {"text": "2024", "value": "2024"}, {"text": "2023", "value": "2023"}]}),
            "menu/make": FakeResponse({"menuItem": {"text": "Tesla", "value": "Tesla"}}),
            "menu/model": FakeResponse({}),
        })
        c = FuelEconomyClient(http)
        assert [m.value for m in c.years()] == ["2024", "2023"]
        assert [m.value for m in c.makes(2024)] == ["Tesla"]  # lone item quirk
        assert c.models(2024, "Nope") == []

    def test_options_use_vehicle_id_as_value(self):
        http = FakeHttp({"menu/options": FakeResponse({"menuItem": [
            {"text": "Auto (S8) 4 cyl, 2.5 L", "value": "47000"},
            {"text": "junk", "value": "abc"}]})})
        opts = FuelEconomyClient(http).options(2023, "Toyota", "Camry")
        assert [(o.id, o.label) for o in opts] == [(47000, "Auto (S8) 4 cyl, 2.5 L")]

    def test_params_are_passed_not_string_built(self):
        http = FakeHttp({"menu/model": FakeResponse({"menuItem": []})})
        FuelEconomyClient(http).models(2023, "Mercedes-Benz & Co")
        assert http.calls[0][1] == {"year": 2023, "make": "Mercedes-Benz & Co"}

    def test_results_are_cached(self):
        http = FakeHttp({"vehicle/47000": FakeResponse(CAMRY)})
        c = FuelEconomyClient(http)
        c.vehicle(47000)
        c.vehicle(47000)
        assert len(http.calls) == 1

    def test_not_found_is_not_cached(self):
        http = FakeHttp({})
        c = FuelEconomyClient(http)
        assert c.vehicle(1) is None and c.vehicle(1) is None
        assert len(http.calls) == 2

    def test_unknown_vehicle_body_without_id_is_none(self):
        http = FakeHttp({"vehicle/5": FakeResponse({"error": "x"})})
        assert FuelEconomyClient(http).vehicle(5) is None

    @pytest.mark.parametrize("resp", [
        FakeResponse(status=500), FakeResponse(..., raw=b"<html>"),
        requests.ConnectionError("down"), requests.Timeout("slow"),
    ])
    def test_upstream_failures_raise(self, resp):
        c = FuelEconomyClient(FakeHttp({"menu/year": resp}))
        with pytest.raises(FuelEconomyError):
            c.years()

    def test_expired_cache_entry_refetches(self, monkeypatch):
        http = FakeHttp({"menu/year": FakeResponse({"menuItem": []})})
        c = FuelEconomyClient(http)
        c.cache.set("k", "v", ttl_s=-1)
        assert c.cache.get("k") is None


# --------------------------------------------------------------------- API


@pytest.fixture
def api():
    http = FakeHttp({
        "menu/year": FakeResponse({"menuItem": [{"text": "2023", "value": "2023"}]}),
        "menu/make": FakeResponse({"menuItem": [{"text": "Toyota", "value": "Toyota"}]}),
        "menu/model": FakeResponse({"menuItem": [{"text": "Camry", "value": "Camry"}]}),
        "menu/options": FakeResponse({"menuItem": [{"text": "Auto, 2.5 L", "value": "47000"}]}),
        "vehicle/47000": FakeResponse(CAMRY),
        "vehicle/47100": FakeResponse(MODEL3),
    })
    fe = FuelEconomyClient(http)
    app.dependency_overrides[get_client] = lambda: fe
    yield TestClient(app), http
    app.dependency_overrides.pop(get_client, None)


@pytest.mark.integration
class TestVehiclesApi:
    def test_cascade_to_specs(self, api):
        c, _ = api
        assert c.get("/api/v1/vehicles/years").json() == [{"label": "2023", "value": "2023"}]
        assert c.get("/api/v1/vehicles/makes", params={"year": 2023}).json()[0]["value"] == "Toyota"
        assert c.get("/api/v1/vehicles/models", params={"year": 2023, "make": "Toyota"}).json()[0]["value"] == "Camry"
        opts = c.get("/api/v1/vehicles/options",
                     params={"year": 2023, "make": "Toyota", "model": "Camry"}).json()
        assert opts == [{"id": 47000, "label": "Auto, 2.5 L"}]
        specs = c.get(f"/api/v1/vehicles/{opts[0]['id']}").json()
        assert specs["type"] == "gas" and specs["mpg"] == 32
        assert specs["tankGal"] is None and specs["needsTankSize"] is True
        assert specs["suggestedTankGal"] == 16.0
        assert specs["source"] == "fueleconomy.gov"

    def test_ev_specs_use_camel_case(self, api):
        c, _ = api
        s = c.get("/api/v1/vehicles/47100").json()
        assert s["rangeMi"] == 341 and s["batteryKwhDerived"] is True

    def test_unknown_vehicle_404(self, api):
        assert api[0].get("/api/v1/vehicles/999").status_code == 404

    def test_validation(self, api):
        c, _ = api
        assert c.get("/api/v1/vehicles/makes").status_code == 422
        assert c.get("/api/v1/vehicles/makes", params={"year": 1900}).status_code == 422
        assert c.get("/api/v1/vehicles/models", params={"year": 2023, "make": ""}).status_code == 422
        assert c.get("/api/v1/vehicles/not-a-number").status_code == 422

    def test_upstream_down_is_502_with_manual_hint(self, api):
        c, http = api
        http.routes["menu/year"] = FakeResponse(status=503)
        r = c.get("/api/v1/vehicles/years")
        assert r.status_code == 502 and "manually" in r.json()["detail"]

    def test_specs_feed_the_optimizer_schema(self, api):
        """A looked-up EV plus a confirmed tank size must be a valid VehicleInput."""
        from app.schemas.optimize import VehicleInput

        c, _ = api
        ev = c.get("/api/v1/vehicles/47100").json()
        VehicleInput(type=ev["type"], range_mi=ev["rangeMi"], battery_kwh=ev["batteryKwh"])
        gas = c.get("/api/v1/vehicles/47000").json()
        VehicleInput(type=gas["type"], mpg=gas["mpg"], tank_gal=gas["suggestedTankGal"])
