from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from app.schemas.vehicle import MenuItem, VehicleOption, VehicleSpecs
from app.services.fueleconomy import FuelEconomyClient, FuelEconomyError, get_client

router = APIRouter(prefix="/vehicles", tags=["vehicles"])

Year = Annotated[int, Query(ge=1984, le=2100)]  # fueleconomy.gov data starts at 1984
Name = Annotated[str, Query(min_length=1, max_length=80)]


def _upstream(exc: FuelEconomyError) -> HTTPException:
    return HTTPException(
        status_code=502,
        detail="The vehicle database (fueleconomy.gov) is unavailable. Try again, "
        "or enter your vehicle's specs manually.",
    )


@router.get("/years", response_model=list[MenuItem])
def list_years(fe: FuelEconomyClient = Depends(get_client)):
    try:
        return fe.years()
    except FuelEconomyError as exc:
        raise _upstream(exc)


@router.get("/makes", response_model=list[MenuItem])
def list_makes(year: Year, fe: FuelEconomyClient = Depends(get_client)):
    try:
        return fe.makes(year)
    except FuelEconomyError as exc:
        raise _upstream(exc)


@router.get("/models", response_model=list[MenuItem])
def list_models(
    year: Year, make: Name, fe: FuelEconomyClient = Depends(get_client)
):
    try:
        return fe.models(year, make)
    except FuelEconomyError as exc:
        raise _upstream(exc)


@router.get("/options", response_model=list[VehicleOption])
def list_options(
    year: Year,
    make: Name,
    model: Name,
    fe: FuelEconomyClient = Depends(get_client),
):
    """Engine/transmission variants of one model; pick one, then GET /vehicles/{id}."""
    try:
        return fe.options(year, make, model)
    except FuelEconomyError as exc:
        raise _upstream(exc)


@router.get("/{vehicle_id}", response_model=VehicleSpecs)
def get_vehicle(vehicle_id: int, fe: FuelEconomyClient = Depends(get_client)):
    try:
        specs = fe.vehicle(vehicle_id)
    except FuelEconomyError as exc:
        raise _upstream(exc)
    if specs is None:
        raise HTTPException(status_code=404, detail="Vehicle not found.")
    return specs
