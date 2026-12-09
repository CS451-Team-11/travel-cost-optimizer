"""Optimization pipeline.

Stages:

    1. generate_candidate_routes -> Routes API (alternatives, tolls, polyline)
    2. find_corridor_stations    -> Places (gas) / NREL (EV) stations + prices
    3. plan_stops                -> greedy "next cheaper station" planner
"""

import asyncio
import bisect
import math
import re
import random
import statistics
import time
from collections import Counter, deque
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone

from app.schemas.optimize import (
    Cost,
    OptimizeRequest,
    OptimizeResult,
    RouteResult,
    Stop,
    Toll,
    VehicleInput,
    Coordinate
)
from app.core.config import settings
from app.services import eia
from app.services.geo import decode_polyline, encode_polyline, haversine_mi, interpolate
import requests
from google.api_core.exceptions import GoogleAPICallError, ResourceExhausted, ServiceUnavailable
from google.maps import places_v1, routing_v2

# Authenticate with the Maps API key (not Application Default Credentials).
client = routing_v2.RoutesClient(client_options={"api_key": settings.maps_api_key})
places_client = places_v1.PlacesClient(client_options={"api_key": settings.maps_api_key})

ProgressFn = Callable[[str, float], None]

METER_CONV = .0006213712  # miles per meter
METERS_PER_MI = 1609.344
STUB_EV_PRICE = 0.42  # $/kWh; chargers publish no reliable prices, so EVs always use a flagged estimate
FuelType = places_v1.FuelOptions.FuelPrice.FuelType
# Places fuel types a vehicle of each grade can use. The cheapest listed one is
# its price at a station. Regular never uses premium; premium never uses regular.
GRADE_FUEL_TYPES = {
    "regular": (FuelType.REGULAR_UNLEADED,),
    "midgrade": (FuelType.MIDGRADE, FuelType.PREMIUM),
    "premium": (FuelType.PREMIUM,),
    "diesel": (FuelType.DIESEL, FuelType.TRUCK_DIESEL),
}
MIN_STATIONS_FOR_MEDIAN = 3

MAX_DETOUR_MI = 8  # round-trip miles off the route; farther stations are dropped
# A station up to MAX_DETOUR_MI / 2 off the route is at most
# sqrt((SAMPLE / 2)^2 + (MAX_DETOUR / 2)^2) = 7.2 mi from the nearest circle
# centre, so with these values no in-budget station falls between circles.
STATION_SAMPLE_MI = 12  # spacing of search circles along the route
STATION_RADIUS_MI = 8
DETOUR_SPEED_MPH = 30
PRICE_FRESH_HOURS = 48  # older Places prices still count, but as "estimated" (and show their age)
MAX_CONCURRENT_SEARCHES = 16
# Places searches are cached by snapped search centre, so overlapping circles
# (across alternative routes and repeat requests) cost one API call.
PLACES_CACHE_TTL_S = 3600
PLACES_CACHE_MAX_ENTRIES = 5000
PLACES_GRID_DEG = 0.02  # search centres snap to this grid (~1.4 mi of latitude)
# Snapping moves a centre by at most ~0.98 mi; widen the circle by that much so
# it still covers the unsnapped one.
PLACES_SNAP_SLACK_MI = 1.0
PLACES_MAX_RETRIES = 3
PLACES_RETRY_BASE_S = 1.0
NREL_ROUTE_SPACING_MI = 0.5  # thin the polyline before sending it to NREL
# When planning circles for alternative routes, a circle already chosen for
# another route is reused if its centre is this close to the route. The default
# radius leaves 0.79 mi of margin over the 7.2 mi worst case above, and wider
# detour budgets keep 0.8 mi (see station_radius_mi), so 0.75 mi is safe.
CIRCLE_ON_ROUTE_MI = 0.75
CIRCLE_SAMPLE_MI = 0.5  # spacing of route points checked for circle coverage


class OptimizationError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class Candidate:
    """A raw route from the routing provider, before pricing."""

    tag: str
    label: str
    description: str
    distance_mi: float
    duration_min: float
    toll_cost: float
    points: list[tuple[float, float]]
    tolls: list[Toll] = field(default_factory=list)


@dataclass
class Station:
    name: str
    address: str
    lat: float
    lng: float
    mile_marker: float
    price: float
    detour_mi: float
    detour_min: float
    source: str  # "live" | "estimated"
    updated_at: datetime | None = None  # when the station last reported this price


class StationList(list):
    """Priced stations (what the planner uses), plus what was left out:
    `unpriced` stations on the route that publish no price for the vehicle's
    fuel, and `states` (counts of the US state seen in station addresses, used to
    pick a regional average price)."""

    def __init__(self, stations=(), unpriced=(), states=None):
        super().__init__(stations)
        self.unpriced: list[Station] = list(unpriced)
        self.states: Counter = states if states is not None else Counter()


"""Cost of the energy consumed over `distance_mi` at `price` ($/gal for gas and
diesel). Used when no stop was bought, so there is no paid price to go on. Gas
has no built-in default: the caller must supply a real or labelled price. EVs
fall back to the flat, flagged estimate."""
def derive_energy_cost(
    distance_mi: float, vehicle: VehicleInput, price: float | None = None
) -> float:
    if vehicle.type == "ev":
        rate = STUB_EV_PRICE if price is None else price
        return round(distance_mi * vehicle.battery_kwh / vehicle.range_mi * rate, 2)
    if price is None:
        raise ValueError("a fuel price is required to cost a gas or diesel trip")
    return round(distance_mi / vehicle.mpg * price, 2)


"""
Convert a Routes API TollInfo into Toll entries (USD only).
The API gives no per-gantry names, only a total per currency, and omits
estimated_price when it knows tolls exist but not their price.
"""
def build_toll_list(tollInfo) -> list[Toll]:
    
    return [
        Toll(name="Route tolls", cost=round(price.units + price.nanos / 1e9, 2))
        for price in tollInfo.estimated_price
        if price.currency_code == "USD"
    ]

def _waypoint(point: Coordinate) -> routing_v2.Waypoint:
    return routing_v2.Waypoint(
        location=routing_v2.Location(lat_lng={"latitude": point.lat, "longitude": point.lng})
    )


async def get_routes(
    origin: Coordinate,
    destination: Coordinate,
    waypoints: list[Coordinate] | tuple[Coordinate, ...] = (),
) -> list[Candidate]:
    org = routing_v2.Waypoint(
        location=routing_v2.Location(
            lat_lng={"latitude": origin.lat, "longitude": origin.lng}
        )
    )
    dest = routing_v2.Waypoint(
        location=routing_v2.Location(
            lat_lng={"latitude": destination.lat, "longitude": destination.lng}
        )
    )

    request = routing_v2.ComputeRoutesRequest(
        origin=org,
        destination=dest,
        intermediates=[_waypoint(w) for w in waypoints],
        travel_mode=routing_v2.RouteTravelMode.DRIVE,
        # The Routes API returns no alternatives for requests with intermediates.
        compute_alternative_routes=not waypoints,
        extra_computations=[routing_v2.ComputeRoutesRequest.ExtraComputation.TOLLS],
    )

    metadata = [
        (
            "x-goog-fieldmask",
            "routes.description,routes.duration,routes.distanceMeters,"
            "routes.polyline.encodedPolyline,routes.travelAdvisory.tollInfo",
        )
    ]

    response = await asyncio.to_thread(
        client.compute_routes, request=request, metadata=metadata
    )
    if not response.routes:
        raise OptimizationError("no_feasible_route", "No route found between these points.")

    candidates = []
    for idx, route in enumerate(response.routes):
        tolls = build_toll_list(route.travel_advisory.toll_info)
        candidates.append(
            Candidate(
                tag=str(idx),
                label=f"Route {idx + 1}",
                description=route.description,
                distance_mi=round(route.distance_meters * METER_CONV, 1),
                duration_min=round(route.duration.total_seconds() / 60),  # proto-plus gives timedelta
                toll_cost=sum(t.cost for t in tolls),
                tolls=tolls,
                points=decode_polyline(route.polyline.encoded_polyline),
            )
        )
    return candidates


async def generate_candidate_routes(req: OptimizeRequest) -> list[Candidate]:
    return await get_routes(req.origin, req.destination, req.waypoints)


def _money(m) -> float:
    return int(m.units) + m.nanos / 1e9


def _reported_at(fp) -> datetime | None:
    """When Places says a price was updated; None if it didn't say."""
    t = fp.update_time
    if t is None or t.year < 2000:  # unset timestamps read as None or the epoch
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _grade_price(place, fuel: str) -> tuple[float, datetime | None] | None:
    """Cheapest USD price of a fuel the vehicle can use, with when it was reported."""
    usable = GRADE_FUEL_TYPES[fuel]
    best = None
    for fp in place.fuel_options.fuel_prices:
        if fp.type_ not in usable or fp.price.currency_code != "USD":
            continue
        price = round(_money(fp.price), 3)
        if price > 0 and (best is None or price < best[0]):
            best = (price, _reported_at(fp))
    return best


def _make_station(place, route_mile, off_route_mi, price, source, updated_at) -> Station:
    detour_mi = round(2 * off_route_mi, 1)
    return Station(
        name=place.display_name.text,
        address=place.formatted_address,
        lat=place.location.latitude,
        lng=place.location.longitude,
        mile_marker=round(route_mile, 1),
        price=price,
        detour_mi=detour_mi,
        detour_min=round(detour_mi / DETOUR_SPEED_MPH * 60, 1),
        source=source,
        updated_at=updated_at,
    )


def _station_from_place(
    place, route_mile: float, off_route_mi: float, fuel: str = "regular"
) -> Station | None:
    """A planner station from a Places result, or None when the station publishes
    no price for `fuel` (it is never given a guessed one). A price reported within
    PRICE_FRESH_HOURS is "live"; an older or undated one is kept but "estimated"."""
    found = _grade_price(place, fuel)
    if found is None:
        return None
    price, updated = found
    fresh = updated is not None and (
        datetime.now(timezone.utc) - updated
    ).total_seconds() <= PRICE_FRESH_HOURS * 3600
    return _make_station(place, route_mile, off_route_mi, price, "live" if fresh else "estimated", updated)


_STATE_RE = re.compile(r",\s*([A-Z]{2})(?:\s+\d{5}(?:-\d{4})?)?(?:,\s*USA)?\s*$")


def _state_of(address: str | None) -> str | None:
    """Two-letter US state from a Google formatted address ("..., Barstow, CA 92311, USA")."""
    m = _STATE_RE.search(address or "")
    return m.group(1) if m else None


def _cumulative_miles(pts: list[tuple[float, float]]) -> list[float]:
    """Miles along the polyline at each vertex."""
    cumulative = [0.0]
    for a, b in zip(pts, pts[1:]):
        cumulative.append(cumulative[-1] + haversine_mi(a, b))
    return cumulative


def _point_at(
    pts: list[tuple[float, float]], cumulative: list[float], mile: float
) -> tuple[float, float]:
    """The coordinate `mile` miles along the polyline."""
    i = min(max(bisect.bisect_right(cumulative, mile) - 1, 0), len(pts) - 2)
    seg = cumulative[i + 1] - cumulative[i]
    return interpolate(pts[i], pts[i + 1], (mile - cumulative[i]) / seg) if seg else pts[i]


def station_radius_mi(max_detour_mi: float) -> float:
    """Search-circle radius that still leaves no in-budget station between circles.
    The default detour budget keeps the original radius; a larger budget widens it."""
    if max_detour_mi <= MAX_DETOUR_MI:
        return STATION_RADIUS_MI
    return math.hypot(STATION_SAMPLE_MI / 2, max_detour_mi / 2) + 0.8


# ---------------------------------------------------------------- Places search

# keyed by (lat cell, lng cell, search radius in miles)
_places_cache: dict[tuple[int, int, float], tuple[float, places_v1.SearchNearbyResponse]] = {}
_places_inflight: dict[tuple[int, int, float], asyncio.Task] = {}
_places_calls: deque[float] = deque()  # monotonic times of recent API calls


def _clear_places_state() -> None:
    _places_cache.clear()
    _places_inflight.clear()
    _places_calls.clear()


async def _acquire_places_slot() -> None:
    """Sliding-window limiter: at most settings.places_requests_per_minute calls
    in any 60s. No awaits between the check and the append, so no lock is needed."""
    while True:
        now = time.monotonic()
        while _places_calls and now - _places_calls[0] >= 60:
            _places_calls.popleft()
        if len(_places_calls) < settings.places_requests_per_minute:
            _places_calls.append(now)
            return
        await asyncio.sleep(60 - (now - _places_calls[0]))


async def _search_nearby(
    cell: tuple[int, int], radius_mi: float = STATION_RADIUS_MI
) -> places_v1.SearchNearbyResponse:
    """One Places call for a grid cell, rate limited, retrying quota/outage errors."""
    center = {"latitude": cell[0] * PLACES_GRID_DEG, "longitude": cell[1] * PLACES_GRID_DEG}
    request = places_v1.SearchNearbyRequest(
        included_types=["gas_station"],
        max_result_count=20,
        rank_preference=places_v1.SearchNearbyRequest.RankPreference.DISTANCE,
        location_restriction=places_v1.SearchNearbyRequest.LocationRestriction(
            circle=places_v1.Circle(
                center=center,
                radius=(radius_mi + PLACES_SNAP_SLACK_MI) * METERS_PER_MI,
            )
        ),
    )
    metadata = [
        (
            "x-goog-fieldmask",
            "places.id,places.displayName,places.formattedAddress,places.location,"
            "places.fuelOptions",
        )
    ]
    for attempt in range(PLACES_MAX_RETRIES + 1):
        await _acquire_places_slot()
        try:
            return await asyncio.to_thread(
                places_client.search_nearby, request=request, metadata=metadata
            )
        except (ResourceExhausted, ServiceUnavailable):
            if attempt == PLACES_MAX_RETRIES:
                raise
            await asyncio.sleep(PLACES_RETRY_BASE_S * 2**attempt * (1 + random.random() / 4))
    raise AssertionError("unreachable")


async def _cached_search(
    center: tuple[float, float], radius_mi: float = STATION_RADIUS_MI
) -> places_v1.SearchNearbyResponse:
    """Cached, de-duplicated Places search around `center` (snapped to the grid).
    Concurrent callers for the same cell share one in-flight request; failures
    are never cached."""
    cell = (round(center[0] / PLACES_GRID_DEG), round(center[1] / PLACES_GRID_DEG))
    key = (*cell, round(radius_mi, 1))
    now = time.monotonic()
    hit = _places_cache.get(key)
    if hit and hit[0] > now:
        return hit[1]

    task = _places_inflight.get(key)
    if task is None:

        async def fetch():
            resp = await _search_nearby(cell, radius_mi)
            if len(_places_cache) >= PLACES_CACHE_MAX_ENTRIES:
                _places_cache.pop(next(iter(_places_cache)))  # oldest insertion
            _places_cache[key] = (time.monotonic() + PLACES_CACHE_TTL_S, resp)
            return resp

        task = asyncio.create_task(fetch())
        _places_inflight[key] = task
        task.add_done_callback(lambda _t: _places_inflight.pop(key, None))
    return await asyncio.shield(task)


def _even_centers(start: float, end: float) -> list[float]:
    """Route miles for circles covering [start, end], at most STATION_SAMPLE_MI apart
    and each within STATION_SAMPLE_MI / 2 of both ends of its share."""
    n = max(1, math.ceil((end - start) / STATION_SAMPLE_MI - 1e-9))
    step = (end - start) / n
    return [start + (k + 0.5) * step for k in range(n)]


def _plan_search_circles(
    routes: list[list[tuple[float, float]]],
) -> tuple[list[tuple[float, float]], list[list[tuple[float, int]]]]:
    """Choose search circles for several routes at once, so stretches the routes
    share (the same highway after they split and rejoin, the run into the
    destination) are searched once.

    The first route gets a circle every STATION_SAMPLE_MI from the start plus
    one at the end. Each later route reuses any circle that sits on it
    (within CIRCLE_ON_ROUTE_MI) for the route points within STATION_SAMPLE_MI / 2
    of it, the same coverage a circle gives its own route, and adds evenly spaced
    circles only over the stretches nothing covers.

    Returns the distinct circle centres and, per route, its (route mile, centre
    index) pairs sorted by mile.
    """
    half = STATION_SAMPLE_MI / 2
    lat_reach = (half + 1) / 69.0  # degrees of latitude; cheap prefilter
    centers: list[tuple[float, float]] = []
    plans: list[list[tuple[float, int]]] = []

    for pts in routes:
        cumulative = _cumulative_miles(pts)
        total = cumulative[-1]
        if not centers:
            miles = [m * STATION_SAMPLE_MI for m in range(int(total // STATION_SAMPLE_MI) + 1)]
            if total - miles[-1] > 1e-6:
                miles.append(total)
            plan = []
            for mile in miles:
                centers.append(_point_at(pts, cumulative, mile))
                plan.append((mile, len(centers) - 1))
            plans.append(plan)
            continue

        n = max(1, math.ceil(total / CIRCLE_SAMPLE_MI))
        sample_miles = [total * k / n for k in range(n + 1)]
        samples = [_point_at(pts, cumulative, m) for m in sample_miles]
        covered = [False] * len(samples)
        plan = []
        for ci, c in enumerate(centers):
            near = [
                (d, k)
                for k, p in enumerate(samples)
                if abs(p[0] - c[0]) <= lat_reach and (d := haversine_mi(c, p)) <= half
            ]
            if not near or min(near)[0] > CIRCLE_ON_ROUTE_MI:
                continue  # not on this route
            for _, k in near:
                covered[k] = True
            plan.append((sample_miles[min(near)[1]], ci))

        # new circles over each uncovered run, widened to the neighbouring
        # covered samples so nothing between samples slips through
        k = 0
        while k < len(samples):
            if covered[k]:
                k += 1
                continue
            j = k
            while j + 1 < len(samples) and not covered[j + 1]:
                j += 1
            start = sample_miles[max(k - 1, 0)]
            end = sample_miles[min(j + 1, len(samples) - 1)]
            for mile in _even_centers(start, end):
                centers.append(_point_at(pts, cumulative, mile))
                plan.append((mile, len(centers) - 1))
            k = j + 1

        plans.append(sorted(plan))
    return centers, plans


async def find_gas_stations_for_routes(
    candidates: list[Candidate], max_detour_mi: float = MAX_DETOUR_MI, fuel: str = "regular"
) -> list[StationList]:
    """Search for stations in overlapping circles along every route and let the
    planner pick; no fuel simulation is needed to decide where to look. Circles
    are planned across all routes together (see _plan_search_circles) and
    searched in one concurrent batch.

    Prices come from Places `fuelOptions` for the vehicle's fuel grade and are
    "live" when recent. A station with no price for that fuel is not offered to
    the planner; it is kept in `.unpriced` as a last resort.
    """
    radius = station_radius_mi(max_detour_mi)
    centers, plans = _plan_search_circles([c.points for c in candidates])

    sem = asyncio.Semaphore(MAX_CONCURRENT_SEARCHES)

    async def search(center: tuple[float, float]):
        async with sem:
            return await _cached_search(center, radius)

    # let every search finish (and be cached) even if one fails, so a retry
    # only repeats the failed cells
    results = await asyncio.gather(*(search(p) for p in centers), return_exceptions=True)
    for r in results:
        if isinstance(r, GoogleAPICallError):
            raise OptimizationError("upstream_error", f"Station search failed: {r.message}") from r
        if isinstance(r, BaseException):
            raise r

    return [
        _stations_from_circles(
            c.points, [(mile, results[i]) for mile, i in plan], radius, max_detour_mi, fuel
        )
        for c, plan in zip(candidates, plans)
    ]


async def find_gas_stations(
    c: Candidate, max_detour_mi: float = MAX_DETOUR_MI, fuel: str = "regular"
) -> StationList:
    """Gas stations along one route (see find_gas_stations_for_routes)."""
    return (await find_gas_stations_for_routes([c], max_detour_mi, fuel))[0]


def _stations_from_circles(
    pts: list[tuple[float, float]],
    circles: list[tuple[float, places_v1.SearchNearbyResponse]],
    radius: float,
    max_detour_mi: float,
    fuel: str = "regular",
) -> StationList:
    """Turn Places results into Stations placed on this route, dropping any
    beyond the detour budget. `circles` pairs each response with the route mile
    its centre sits at."""
    cumulative = _cumulative_miles(pts)
    stations: dict[str, Station] = {}
    unpriced: dict[str, Station] = {}
    states: Counter = Counter()
    seen: set[str] = set()
    for center_mile, resp in circles:
        # only the vertices near this circle can be a station's closest point
        reach = radius + PLACES_SNAP_SLACK_MI + 1
        lo = max(0, bisect.bisect_left(cumulative, center_mile - reach) - 1)
        hi = min(len(pts), bisect.bisect_right(cumulative, center_mile + reach) + 1)
        for place in resp.places:
            if place.id in seen:
                continue
            here = (place.location.latitude, place.location.longitude)
            idx = min(range(lo, hi), key=lambda j: haversine_mi(here, pts[j]))
            off_route = haversine_mi(here, pts[idx])
            if 2 * off_route > max_detour_mi:
                continue
            seen.add(place.id)
            if state := _state_of(place.formatted_address):
                states[state] += 1
            station = _station_from_place(place, cumulative[idx], off_route, fuel)
            if station is not None:
                stations[place.id] = station
            else:
                unpriced[place.id] = _make_station(
                    place, cumulative[idx], off_route, 0.0, "estimated", None
                )

    by_mile = lambda s: s.mile_marker  # noqa: E731
    return StationList(
        sorted(stations.values(), key=by_mile),
        sorted(unpriced.values(), key=by_mile),
        states,
    )


def parse_ev_price(text: str | None) -> float | None:
    """$/kWh from NREL's free-text `ev_pricing`; None when it isn't per-kWh
    (per-minute, per-session, "varies") so the caller can fall back."""
    if not text:
        return None
    t = text.lower()
    if m := re.search(r"\$\s*(\d+(?:\.\d+)?)\s*(?:/|per)?\s*kwh", t):
        return float(m.group(1))
    if "$" not in t and re.search(r"\bfree\b", t):
        return 0.0
    return None


def _nearest_vertex(pts: list[tuple[float, float]], here: tuple[float, float]) -> int:
    """Closest polyline vertex: scan every 20th point, then refine around the best."""
    step = 20
    coarse = min(range(0, len(pts), step), key=lambda j: haversine_mi(here, pts[j]))
    lo, hi = max(0, coarse - step), min(len(pts), coarse + step + 1)
    return min(range(lo, hi), key=lambda j: haversine_mi(here, pts[j]))


def _nrel_route_wkt(pts: list[tuple[float, float]], cumulative: list[float]) -> str:
    thinned, next_mile = [], 0.0
    for p, mile in zip(pts, cumulative):
        if mile >= next_mile:
            thinned.append(p)
            next_mile = mile + NREL_ROUTE_SPACING_MI
    if thinned[-1] != pts[-1]:
        thinned.append(pts[-1])
    return "LINESTRING(" + ", ".join(f"{lng:.5f} {lat:.5f}" for lat, lng in thinned) + ")"


async def find_ev_stations(
    c: Candidate, max_detour_mi: float = MAX_DETOUR_MI
) -> list[Station]:
    """Public DC fast chargers within the detour budget of the route, from NREL's
    Alternative Fuel Stations `nearby-route` search (a single call per route).

    NREL has no live prices, only a listed `ev_pricing` string. Stations whose
    string parses to $/kWh use it; the rest get the median of the parsed prices
    on this route (or the stub price if there are none). Both are "estimated".
    """
    pts = c.points
    cumulative = _cumulative_miles(pts)

    def fetch() -> list[dict]:
        resp = requests.post(
            f"{settings.nrel_base_url}/nearby-route.json",
            data={
                "api_key": settings.nrel_api_key,
                "route": _nrel_route_wkt(pts, cumulative),
                "distance": max_detour_mi / 2,
                "fuel_type": "ELEC",
                "ev_charging_level": "dc_fast",
                "access": "public",
                "status": "E",
            },
            timeout=60,
        )
        resp.raise_for_status()
        return resp.json()["fuel_stations"]

    try:
        raw = await asyncio.to_thread(fetch)
    except requests.RequestException as e:
        raise OptimizationError("upstream_error", f"Charger search failed: {e}") from e

    located = []
    for st in raw:
        here = (st["latitude"], st["longitude"])
        idx = _nearest_vertex(pts, here)
        off_route = haversine_mi(here, pts[idx])
        if 2 * off_route <= max_detour_mi:
            located.append((st, cumulative[idx], off_route))

    listed = {st["id"]: parse_ev_price(st.get("ev_pricing")) for st, _, _ in located}
    paid = [p for p in listed.values() if p]
    fallback = round(statistics.median(paid), 3) if len(paid) >= 3 else STUB_EV_PRICE

    stations = []
    for st, mile, off_route in located:
        price = listed[st["id"]]
        detour_mi = round(2 * off_route, 1)
        stations.append(
            Station(
                name=st["station_name"],
                address=", ".join(
                    x for x in (st.get("street_address"), st.get("city"), st.get("state")) if x
                ),
                lat=st["latitude"],
                lng=st["longitude"],
                mile_marker=round(mile, 1),
                price=fallback if price is None else price,
                detour_mi=detour_mi,
                detour_min=round(detour_mi / DETOUR_SPEED_MPH * 60, 1),
                source="estimated",
            )
        )
    return sorted(stations, key=lambda s: s.mile_marker)


async def find_corridor_stations(req: OptimizeRequest, c: Candidate) -> list[Station]:
    detour = req.options.max_detour_mi
    if req.vehicle.type == "ev":
        return await find_ev_stations(c, detour)
    return await find_gas_stations(c, detour, req.vehicle.fuel)


async def find_corridor_stations_for_routes(
    req: OptimizeRequest, candidates: list[Candidate]
) -> dict[str, list[Station]]:
    """Stations for every candidate, searched concurrently.

    EV routes the starting charge covers need no stop (plan_stops always drives
    straight to the destination when it can) and are priced at a flat rate, so
    they are not searched at all. Gas routes are always searched, even with no
    stop needed: the stations found price the trip (see reference_price)."""
    stations: dict[str, list[Station]] = {c.tag: StationList() for c in candidates}
    detour = req.options.max_detour_mi
    if req.vehicle.type == "ev":
        todo = [c for c in candidates if needs_stop(req, c)]
        found = await asyncio.gather(*(find_ev_stations(c, detour) for c in todo))
    else:
        todo = candidates
        found = await find_gas_stations_for_routes(todo, detour, req.vehicle.fuel)
    stations.update({c.tag: s for c, s in zip(todo, found)})
    return stations


def full_range_mi(v: VehicleInput) -> float:
    return v.range_mi if v.type == "ev" else v.mpg * v.tank_gal


def needs_stop(req: OptimizeRequest, c: Candidate) -> bool:
    """False when the starting fuel, above the reserve, reaches the destination."""
    # same arithmetic as plan_stops, so the two agree exactly at the boundary
    full = full_range_mi(req.vehicle)
    fuel = full * req.options.start_fuel_pct / 100
    reserve = full * req.options.reserve_pct / 100
    return c.distance_mi > fuel - reserve


def plan_stops(
    req: OptimizeRequest, c: Candidate, stations: list[Station]
) -> list[Stop]:
    """Greedy "next cheaper station" planner.

    At each station: if a cheaper station (or the destination) is within reach of
    a full tank, buy only enough to get there; otherwise fill up and drive to the
    cheapest station in reach. Fuel is tracked in miles of range and never drops
    below the reserve. From the start nothing can be bought, so the first stop is
    the cheapest station within the starting range.
    """
    v, opts = req.vehicle, req.options
    ev = v.type == "ev"
    full = full_range_mi(v)
    reserve = full * opts.reserve_pct / 100
    fuel = full * opts.start_fuel_pct / 100  # miles of range in the tank
    if fuel - reserve <= 0:
        raise OptimizationError("no_feasible_route", "Starting fuel is below the reserve level.")

    dest = Station("Destination", "", 0.0, 0.0, c.distance_mi, 0.0, 0.0, 0.0, "estimated")
    ahead = sorted(
        [s for s in stations if 0 < s.mile_marker < c.distance_mi] + [dest],
        key=lambda s: s.mile_marker,
    )

    def in_reach(here: float, usable: float) -> list[Station]:
        return [s for s in ahead if here < s.mile_marker <= here + usable]

    def unreachable(here: float, usable: float) -> OptimizationError:
        return OptimizationError(
            "no_feasible_route",
            f"No station reachable within {usable:.0f} miles after mile {here:.0f}.",
        )

    def cheapest(options: list[Station]) -> Station:
        return min(options, key=lambda s: (s.price, -s.mile_marker))

    buys: list[tuple[Station, float]] = []  # (station, miles of range bought)
    here = 0.0
    options = in_reach(here, fuel - reserve)
    if not options:
        raise unreachable(here, fuel - reserve)
    nxt = cheapest(options)
    fuel -= nxt.mile_marker - here
    here = nxt.mile_marker

    while nxt is not dest:
        options = in_reach(here, full - reserve)
        if not options:
            raise unreachable(here, full - reserve)
        cheaper = next((s for s in options if s.price < nxt.price), None)
        if cheaper:
            target = cheaper
            buy = max(0.0, target.mile_marker - here + reserve - fuel)
        else:
            target = cheapest(options)
            buy = full - fuel
        if buy > 1e-9:
            buys.append((nxt, buy))
        fuel += buy - (target.mile_marker - here)
        here = target.mile_marker
        nxt = target

    per_mile = (v.battery_kwh / v.range_mi) if ev else (1 / v.mpg)  # kWh or gal per mile
    stops = []
    for i, (s, buy) in enumerate(buys):
        amount = round(buy * per_mile, 2)
        stops.append(
            Stop(
                id=f"{c.tag}-stop-{i + 1}",
                type="charging" if ev else "fuel",
                name=s.name,
                address=s.address,
                lat=s.lat,
                lng=s.lng,
                mile_marker=s.mile_marker,
                price=s.price,
                price_unit="kWh" if ev else "gal",
                amount=amount,
                cost=round(amount * s.price, 2),
                detour_mi=s.detour_mi,
                detour_min=s.detour_min,
                price_source=s.source,  # type: ignore[arg-type]
                price_updated_at=s.updated_at,
            )
        )
    return stops


def energy_cost(
    v: VehicleInput, distance_mi: float, stops: list[Stop], fallback_price: float | None = None
) -> float:
    """Value the energy *consumed* at the average price actually paid (weighted by
    amount bought), so the starting tank is priced like the rest and routes stay
    comparable. A trip with no stops has no paid price, so it uses
    `fallback_price` (required for gas and diesel; EVs default to the flat
    estimate)."""
    bought = sum(s.amount for s in stops)
    if bought <= 0:
        return derive_energy_cost(distance_mi, v, fallback_price)
    per_mile = (v.battery_kwh / v.range_mi) if v.type == "ev" else (1 / v.mpg)
    return round(distance_mi * per_mile * sum(s.cost for s in stops) / bought, 2)


@dataclass
class ReferencePrice:
    """A price to use when there is no price paid on the route to go on."""

    price: float  # $/gal
    basis: str  # "station_median" | "eia"
    detail: str  # reads after "the ...", e.g. "median of 12 nearby stations"


async def reference_price(fuel: str, stations: StationList) -> ReferencePrice | None:
    """Best available stand-in price for `fuel` near this route, in order:
    the median of at least MIN_STATIONS_FOR_MEDIAN priced stations on the route,
    then the EIA average (the route's state, its region, then national), then a
    median of fewer stations. None if there is nothing to go on."""
    prices = [s.price for s in stations]

    def median() -> ReferencePrice:
        n = len(prices)
        what = f"{n} nearby station{'s' if n != 1 else ''}"
        return ReferencePrice(round(statistics.median(prices), 3), "station_median", f"median of {what}")

    if len(prices) >= MIN_STATIONS_FOR_MEDIAN:
        return median()
    state = stations.states.most_common(1)[0][0] if stations.states else None
    found = await eia.client.latest_async(fuel, state)
    if found:
        where = found.area if found.scope != "region" else f"{found.area} region"
        return ReferencePrice(found.price, "eia", f"{where} average (EIA, week of {found.period})")
    return median() if prices else None


def _per_gal(price: float) -> str:
    return f"${price:.2f}/gal"


async def _plan_route(
    req: OptimizeRequest, c: Candidate, found: list[Station]
) -> tuple[list[Stop], str | None]:
    """Plan stops from priced stations. If that is infeasible only because
    stations without a published price were skipped, retry with those priced at
    the reference price; the stops that use them stay marked "estimated" and the
    route gets a note."""
    try:
        return plan_stops(req, c, found), None
    except OptimizationError as exc:
        unpriced = getattr(found, "unpriced", [])
        if exc.code != "no_feasible_route" or not unpriced:
            raise
        ref = await reference_price(req.vehicle.fuel, found)  # type: ignore[arg-type]
        if ref is None:
            raise
        guessed = [replace(s, price=ref.price, source="estimated", updated_at=None) for s in unpriced]
        try:
            stops = plan_stops(req, c, sorted([*found, *guessed], key=lambda s: s.mile_marker))
        except OptimizationError:
            raise exc from None  # report the original, priced-stations failure
        keys = {(s.name, s.mile_marker) for s in guessed}
        if not any((s.name, s.mile_marker) in keys for s in stops):
            return stops, None
        return stops, (
            f"Some stops are at stations that don't list a {req.vehicle.fuel} price, "
            f"so they are estimated at {_per_gal(ref.price)}, the {ref.detail}."
        )


# ---------------------------------------------------------------- pipeline


async def optimize(req: OptimizeRequest, report: ProgressFn) -> OptimizeResult:
    report("routing", 0.05)
    candidates = await generate_candidate_routes(req)

    report("pricing", 0.35)
    stations = await find_corridor_stations_for_routes(req, candidates)

    report("optimizing", 0.7)
    v = req.vehicle
    routes: list[RouteResult] = []
    infeasible: list[OptimizationError] = []
    for c in candidates:
        try:
            stops, note = await _plan_route(req, c, stations[c.tag])
            if stops:
                energy = energy_cost(v, c.distance_mi, stops)
            elif v.type == "ev":
                energy = derive_energy_cost(c.distance_mi, v)
                note = (
                    f"No charging stop needed. Chargers list no reliable prices, so this "
                    f"uses a typical ${STUB_EV_PRICE:.2f}/kWh."
                )
            else:
                ref = await reference_price(v.fuel, stations[c.tag])  # type: ignore[arg-type]
                if ref is None:
                    raise OptimizationError(
                        "no_price_data",
                        f"No {v.fuel} prices were found along this route, and no average "
                        "price is available. Try again later.",
                    )
                energy = derive_energy_cost(c.distance_mi, v, ref.price)
                note = (
                    f"No fuel stop needed. Priced at {_per_gal(ref.price)}, "
                    f"the {ref.detail}."
                )
        except OptimizationError as exc:
            # One route with no usable stations (e.g. a remote highway) shouldn't
            # sink the others; the run only fails if no route works.
            if exc.code not in ("no_feasible_route", "no_price_data"):
                raise
            infeasible.append(exc)
            continue
        routes.append(
            RouteResult(
                id=f"route-{c.tag}",
                tag=c.tag,  # type: ignore[arg-type]
                label=c.label,
                description=c.description,
                distance_mi=c.distance_mi,
                duration_min=c.duration_min,
                cost=Cost(
                    energy=energy,
                    tolls=c.toll_cost,
                    total=round(energy + c.toll_cost, 2),
                ),
                polyline=encode_polyline(c.points),
                stops=stops,
                tolls=c.tolls,
                price_note=note,
            )
        )

    if not routes:
        raise infeasible[0]

    best = min(routes, key=lambda r: r.cost.total)
    return OptimizeResult(
        routes=routes,
        recommended_route_id=best.id,
        price_as_of=datetime.now(timezone.utc),
    )
