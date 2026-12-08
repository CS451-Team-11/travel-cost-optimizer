"""Average retail fuel prices from the U.S. EIA (weekly), used only as a
labelled fallback when no station on a route publishes a usable price.

API: https://www.eia.gov/opendata/documentation.php  (free key, EIA_API_KEY)
Route petroleum/pri/gnd; `duoarea` is the area code, `product` the fuel.

Lookup order for a state: its own series (9 states have one), then its PADD
region, then the U.S. average. A missing or failing area just moves on.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Callable

import requests

from app.core.config import settings
from app.services.cache import TTLCache

logger = logging.getLogger(__name__)

PRODUCT = {"regular": "EPMR", "midgrade": "EPMM", "premium": "EPMP", "diesel": "EPD2D"}

AREA_NAMES = {
    "NUS": "U.S.", "R1X": "New England", "R1Y": "Central Atlantic", "R1Z": "Lower Atlantic",
    "R20": "Midwest", "R30": "Gulf Coast", "R40": "Rocky Mountain", "R50": "West Coast",
    "SCA": "California", "SCO": "Colorado", "SFL": "Florida", "SMA": "Massachusetts",
    "SMN": "Minnesota", "SNY": "New York", "SOH": "Ohio", "STX": "Texas", "SWA": "Washington",
}

STATE_SERIES = {
    "CA": "SCA", "CO": "SCO", "FL": "SFL", "MA": "SMA", "MN": "SMN",
    "NY": "SNY", "OH": "SOH", "TX": "STX", "WA": "SWA",
}

_PADD_STATES = {
    "R1X": "CT ME MA NH RI VT",
    "R1Y": "DE DC MD NJ NY PA",
    "R1Z": "FL GA NC SC VA WV",
    "R20": "IL IN IA KS KY MI MN MO NE ND OH OK SD TN WI",
    "R30": "AL AR LA MS NM TX",
    "R40": "CO ID MT UT WY",
    "R50": "AK AZ CA HI NV OR WA",
}
PADD_OF_STATE = {st: code for code, states in _PADD_STATES.items() for st in states.split()}

# A weekly national average outside this range means bad data, not a price.
PRICE_RANGE = (1.0, 15.0)


@dataclass(frozen=True)
class EiaPrice:
    price: float  # $/gal
    period: str  # week the price describes, YYYY-MM-DD
    area: str  # "California", "Midwest", "U.S."
    scope: str  # "state" | "region" | "national"


def areas_for(state: str | None) -> list[str]:
    """Area codes to try, most specific first."""
    st = (state or "").upper()
    out = []
    if st in STATE_SERIES:
        out.append(STATE_SERIES[st])
    if st in PADD_OF_STATE:
        out.append(PADD_OF_STATE[st])
    out.append("NUS")
    return out


HttpGet = Callable[..., requests.Response]


class EiaClient:
    def __init__(self, http_get: HttpGet | None = None):
        self._http_get = http_get
        self.cache = TTLCache(max_items=256)

    def _fetch(self, product: str, area: str) -> EiaPrice | None:
        key = (product, area)
        hit = self.cache.get(key)
        if hit is not None:
            return hit
        get = self._http_get or requests.get
        try:
            resp = get(
                f"{settings.eia_base_url}/petroleum/pri/gnd/data/",
                params={
                    "api_key": settings.eia_api_key,
                    "frequency": "weekly",
                    "data[0]": "value",
                    "facets[product][]": product,
                    "facets[duoarea][]": area,
                    "sort[0][column]": "period",
                    "sort[0][direction]": "desc",
                    "length": 1,
                },
                timeout=settings.eia_timeout_s,
            )
            if resp.status_code != 200:
                logger.warning("EIA returned HTTP %s for %s/%s", resp.status_code, product, area)
                return None
            rows = resp.json()["response"]["data"]
            if not rows:
                return None
            price = float(rows[0]["value"])  # EIA sends values as strings
            period = str(rows[0]["period"])
        except (requests.RequestException, ValueError, KeyError, TypeError, IndexError) as exc:
            logger.warning("EIA lookup failed for %s/%s: %s", product, area, exc)
            return None
        if not PRICE_RANGE[0] <= price <= PRICE_RANGE[1]:
            return None
        scope = "national" if area == "NUS" else "state" if area.startswith("S") else "region"
        found = EiaPrice(price=round(price, 3), period=period, area=AREA_NAMES.get(area, area), scope=scope)
        self.cache.set(key, found, settings.eia_cache_ttl_s)  # failures are never cached
        return found

    def latest(self, fuel: str, state: str | None = None) -> EiaPrice | None:
        """Latest weekly average for a fuel grade near `state`; None if unavailable."""
        product = PRODUCT.get(fuel)
        if not settings.eia_api_key or product is None:
            return None
        for area in areas_for(state):
            if (found := self._fetch(product, area)) is not None:
                return found
        return None

    async def latest_async(self, fuel: str, state: str | None = None) -> EiaPrice | None:
        return await asyncio.to_thread(self.latest, fuel, state)


client = EiaClient()
