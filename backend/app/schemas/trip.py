from datetime import datetime
from typing import Any

from pydantic import Field, field_validator

from app.schemas.optimize import CamelModel


class TripCreate(CamelModel):
    """`plan` is the frontend TripPlan (trip, vehicle, routes, selectedRouteId)."""

    plan: dict[str, Any]

    @field_validator("plan")
    @classmethod
    def has_routes(cls, plan: dict[str, Any]) -> dict[str, Any]:
        routes = plan.get("routes")
        if not isinstance(routes, list) or not routes:
            raise ValueError("A trip needs at least one calculated route.")
        for route in routes:
            if not isinstance(route, dict) or not isinstance(route.get("totalCost"), (int, float)):
                raise ValueError("Each route needs a numeric totalCost.")
        return plan


class TripUpdate(TripCreate):
    """Replaces a saved trip's plan (e.g. after adding a stop and recalculating)."""


class MemberOut(CamelModel):
    user_id: int
    name: str
    is_owner: bool


class TripOut(CamelModel):
    id: int
    name: str
    plan: dict[str, Any]
    owner_id: int
    is_owner: bool
    join_code: str | None  # only the owner sees it
    members: list[MemberOut]  # owner first
    created_at: datetime


class JoinRequest(CamelModel):
    code: str = Field(min_length=1, max_length=32)


class PaymentCreate(CamelModel):
    # Omit to mark your own share as paid. The owner may record it for a member.
    user_id: int | None = None


class SplitMemberOut(CamelModel):
    user_id: int
    name: str
    is_owner: bool
    share_cents: int
    paid_cents: int
    owed_cents: int


class TransferOut(CamelModel):
    from_id: int
    to_id: int
    amount_cents: int


class SplitOut(CamelModel):
    trip_id: int
    route_id: str
    total_cents: int
    driver_id: int
    members: list[SplitMemberOut]
    transfers: list[TransferOut]
