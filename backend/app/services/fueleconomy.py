"""Vehicle data from the U.S. DOE/EPA fueleconomy.gov web services.

Docs: https://www.fueleconomy.gov/feg/ws/index.shtml  (free, no API key)

Flow: year -> make -> model -> options (variants) -> vehicle record.
The menu endpoints return {text, value} pairs; for "options" the value is the
vehicle id used by GET /vehicle/{id}.

Two gaps in the data, handled explicitly rather than guessed silently:
  * No tank capacity anywhere in the dataset -> `needs_tank_size` + a labelled
    class-based suggestion.
  * No battery capacity -> derived from range x kWh/100mi (flagged).
"""

from __future__ import annotations

import threading
import time
from typing import Any, Callable

import requests

from app.core.config import settings
from app.schemas.vehicle import MenuItem, VehicleOption, VehicleSpecs

# Same sanity ranges as the frontend's manual form; records outside them are
# treated as bad data instead of producing a nonsense cost estimate.
MPG_RANGE = (3, 150)
EV_RANGE_MI = (20, 800)
BATTERY_KWH = (10, 250)

# fueleconomy.gov primary fuel -> the fuel grade the planner prices.
_GRADE = {
    "regular gasoline": "regular",
    "midgrade gasoline": "midgrade",
    "premium gasoline": "premium",
    "diesel": "diesel",
}


class FuelEconomyError(Exception):
    """fueleconomy.gov was unreachable or returned something unusable."""


class _TTLCache:
    """Tiny thread-safe cache with expiry and a size cap (oldest entry evicted)."""

    def __init__(self, max_items: int = 4096):
        self._data: dict[Any, tuple[float, Any]] = {}
        self._lock = threading.Lock()
        self._max = max_items

    def get(self, key):
        with self._lock:
            hit = self._data.get(key)
            if hit is None:
                return None
            if hit[0] < time.monotonic():
                del self._data[key]
                return None
            return hit[1]

    def set(self, key, value, ttl_s: float):
        with self._lock:
            if len(self._data) >= self._max:
                self._data.pop(next(iter(self._data)))
            self._data[key] = (time.monotonic() + ttl_s, value)

    def clear(self):
        with self._lock:
            self._data.clear()


HttpGet = Callable[..., requests.Response]


class FuelEconomyClient:
    def __init__(self, http_get: HttpGet | None = None):
        # Resolved lazily so tests can swap requests.get or pass a fake.
        self._http_get = http_get
        self.cache = _TTLCache()

    # ------------------------------------------------------------ transport

    def _get_json(self, path: str, params: dict | None = None) -> Any | None:
        """GET and parse JSON. Returns None on 404 (unknown vehicle id)."""
        get = self._http_get or requests.get
        url = f"{settings.fueleconomy_base_url}/{path.lstrip('/')}"
        try:
            resp = get(
                url,
                params=params,
                headers={"Accept": "application/json"},
                timeout=settings.fueleconomy_timeout_s,
            )
        except requests.RequestException as exc:
            raise FuelEconomyError(f"fueleconomy.gov request failed: {exc}") from exc
        if resp.status_code == 404:
            return None
        if resp.status_code != 200:
            raise FuelEconomyError(f"fueleconomy.gov returned HTTP {resp.status_code}")
        if not resp.content or not resp.content.strip():
            return None
        try:
            return resp.json()
        except ValueError as exc:
            raise FuelEconomyError("fueleconomy.gov returned invalid JSON") from exc

    def _cached(self, key, ttl_s: float, fetch: Callable[[], Any]):
        hit = self.cache.get(key)
        if hit is not None:
            return hit
        value = fetch()
        # Don't cache "not found": a vehicle may appear later and 404s are cheap.
        if value is not None:
            self.cache.set(key, value, ttl_s)
        return value

    # --------------------------------------------------------------- menus

    def _menu(self, path: str, params: dict | None = None) -> list[MenuItem]:
        def fetch():
            data = self._get_json(path, params)
            return _parse_menu(data)

        return self._cached(
            ("menu", path, tuple(sorted((params or {}).items()))),
            settings.fueleconomy_menu_ttl_s,
            fetch,
        ) or []

    def years(self) -> list[MenuItem]:
        return self._menu("vehicle/menu/year")

    def makes(self, year: int) -> list[MenuItem]:
        return self._menu("vehicle/menu/make", {"year": year})

    def models(self, year: int, make: str) -> list[MenuItem]:
        return self._menu("vehicle/menu/model", {"year": year, "make": make})

    def options(self, year: int, make: str, model: str) -> list[VehicleOption]:
        items = self._menu(
            "vehicle/menu/options", {"year": year, "make": make, "model": model}
        )
        out = []
        for item in items:
            try:
                out.append(VehicleOption(id=int(item.value), label=item.label))
            except ValueError:
                continue  # skip entries whose value isn't a vehicle id
        return out

    # ------------------------------------------------------------- vehicle

    def vehicle(self, vehicle_id: int) -> VehicleSpecs | None:
        def fetch():
            raw = self._get_json(f"vehicle/{vehicle_id}")
            if not isinstance(raw, dict) or "id" not in raw:
                return None
            return normalize_vehicle(raw)

        return self._cached(
            ("vehicle", vehicle_id), settings.fueleconomy_vehicle_ttl_s, fetch
        )


# ---------------------------------------------------------------- parsing


def _parse_menu(data: Any) -> list[MenuItem]:
    """The JSON menu is {"menuItem": [...]}, but a lone item comes back as a
    bare object instead of a one-element list, and an empty menu as null/{}."""
    if not isinstance(data, dict):
        return []
    items = data.get("menuItem")
    if items is None:
        return []
    if isinstance(items, dict):
        items = [items]
    out = []
    for item in items:
        if not isinstance(item, dict) or item.get("value") in (None, ""):
            continue
        value = str(item["value"])
        out.append(MenuItem(label=str(item.get("text") or value), value=value))
    return out


def _num(raw: dict, key: str) -> float | None:
    """Numeric field, or None if absent, blank or zero (the dataset uses 0 for 'n/a')."""
    try:
        value = float(raw.get(key))
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


# Ordered: more specific words first ("subcompact" contains "compact").
_TANK_BY_CLASS: list[tuple[str, float]] = [
    ("two seater", 15.0),
    ("minicompact", 12.0),
    ("subcompact", 13.0),
    ("small station wagon", 14.0),
    ("midsize station wagon", 16.0),
    ("compact", 14.0),
    ("midsize", 16.0),
    ("large car", 18.0),
    ("small sport utility", 15.0),
    ("standard sport utility", 21.0),
    ("small pickup", 19.0),
    ("standard pickup", 26.0),
    ("minivan", 20.0),
    ("van", 24.0),
    ("special purpose", 20.0),
]


def suggest_tank_gal(vehicle_class: str | None) -> float:
    """Rough tank size for a fueleconomy.gov class. A UI default to confirm, not data."""
    vc = (vehicle_class or "").lower()
    for needle, gallons in _TANK_BY_CLASS:
        if needle in vc:
            return gallons
    return 16.0


def _describe(raw: dict) -> str:
    parts = []
    if raw.get("eng_dscr"):
        parts.append(str(raw["eng_dscr"]))
    if _num(raw, "cylinders") and _num(raw, "displ"):
        parts.append(f"{int(raw['cylinders'])} cyl, {float(raw['displ']):g} L")
    elif _num(raw, "cylinders"):
        parts.append(f"{int(raw['cylinders'])} cyl")
    if raw.get("trany"):
        parts.append(str(raw["trany"]))
    if raw.get("drive"):
        parts.append(str(raw["drive"]))
    return ", ".join(parts)


def normalize_vehicle(raw: dict) -> VehicleSpecs:
    fuel = str(raw.get("fuelType1") or raw.get("fuelType") or "").strip()
    atv = str(raw.get("atvType") or "").strip()
    base = dict(
        id=int(raw["id"]),
        year=int(raw.get("year") or 0),
        make=str(raw.get("make") or ""),
        model=str(raw.get("model") or ""),
        description=_describe(raw),
        vehicle_class=raw.get("VClass") or None,
        fuel_type=fuel or "Unknown",
    )
    warnings: list[str] = []

    def unsupported(reason: str) -> VehicleSpecs:
        return VehicleSpecs(**base, supported=False, warnings=[reason])

    # ---- electric
    if fuel.lower() == "electricity" or atv == "EV":
        range_mi = _num(raw, "range")
        kwh_per_100mi = _num(raw, "combE")
        if not range_mi or not kwh_per_100mi:
            return unsupported(
                "fueleconomy.gov has no range or efficiency for this EV. "
                "Enter its specs manually."
            )
        battery = round(range_mi * kwh_per_100mi / 100, 1)
        if not (EV_RANGE_MI[0] <= range_mi <= EV_RANGE_MI[1]
                and BATTERY_KWH[0] <= battery <= BATTERY_KWH[1]):
            return unsupported("This record's numbers look wrong. Enter specs manually.")
        return VehicleSpecs(
            **base,
            supported=True,
            type="ev",
            range_mi=range_mi,
            battery_kwh=battery,
            battery_kwh_derived=True,
        )

    # ---- gasoline, diesel and their hybrids
    if fuel.lower() in _GRADE:
        grade = _GRADE[fuel.lower()]
        mpg = _num(raw, "comb08")
        if not mpg or not (MPG_RANGE[0] <= mpg <= MPG_RANGE[1]):
            return unsupported(
                "fueleconomy.gov has no usable MPG for this vehicle. Enter specs manually."
            )
        is_hybrid = atv in ("Hybrid", "Plug-in Hybrid")
        if atv == "Plug-in Hybrid":
            warnings.append(
                "Plug-in hybrid: the plan uses gasoline only (MPG with the battery empty)."
            )
        if grade == "premium":
            warnings.append(
                "The EPA lists premium fuel for this vehicle, so the trip is priced on premium. "
                "If your owner's manual says regular is fine, change the fuel grade."
            )
        return VehicleSpecs(
            **base,
            supported=True,
            type="hybrid" if is_hybrid else "gas",
            mpg=mpg,
            fuel=grade,
            needs_tank_size=True,
            suggested_tank_gal=suggest_tank_gal(base["vehicle_class"]),
            warnings=warnings,
        )

    # ---- everything else (diesel, CNG, hydrogen, ...)
    return unsupported(
        f"{fuel or 'This fuel type'} isn't supported yet: the planner prices gasoline, "
        "diesel and electric charging. Enter specs manually to approximate."
    )


client = FuelEconomyClient()


def get_client() -> FuelEconomyClient:
    """FastAPI dependency (overridable in tests)."""
    return client
