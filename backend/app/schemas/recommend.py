from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.optimize import CamelModel

Category = Literal["scenic", "parks", "overnight"]


class FuelStopInput(CamelModel):
    name: str = Field(max_length=200)
    mile_marker: float = Field(ge=0)


class RecommendRequest(CamelModel):
    """The route the user picked on the results screen, plus what they want."""

    polyline: str = Field(min_length=4, max_length=200_000)  # encoded, precision 5
    distance_mi: float = Field(gt=0)
    duration_min: float = Field(gt=0)
    origin_label: str = Field(default="", max_length=200)
    destination_label: str = Field(default="", max_length=200)
    passengers: int = Field(default=1, ge=1, le=10)
    fuel_stops: list[FuelStopInput] = Field(default_factory=list, max_length=30)
    categories: list[Category] = Field(min_length=1, max_length=3)
    note: str = Field(default="", max_length=300)


class Recommendation(CamelModel):
    id: str  # Google place id
    category: Category
    name: str
    address: str
    lat: float
    lng: float
    mile_marker: float
    hours_in: float  # hours of driving from the start to reach this point
    detour_mi: float  # round trip off the route
    detour_min: float
    rating: float | None = None
    user_rating_count: int | None = None
    reason: str


class RecommendResult(CamelModel):
    summary: str
    recommendations: list[Recommendation]


RecommendStage = Literal["queued", "searching", "done"]
RecommendErrorCode = Literal["no_recommendations", "upstream_error", "internal_error"]


class RecommendJobError(CamelModel):
    code: RecommendErrorCode
    message: str


class RecommendJob(CamelModel):
    id: str
    status: Literal["queued", "running", "succeeded", "failed"]
    stage: RecommendStage
    progress: float = Field(ge=0, le=1)
    created_at: datetime
    updated_at: datetime
    result: RecommendResult | None = None
    error: RecommendJobError | None = None
