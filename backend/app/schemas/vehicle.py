from typing import Literal

from app.schemas.optimize import CamelModel


class MenuItem(CamelModel):
    """One choice in a year/make/model/option dropdown."""
    label: str
    value: str


class VehicleOption(CamelModel):
    """A trim/engine/transmission variant. `id` is the fueleconomy.gov vehicle id."""
    id: int
    label: str


class VehicleSpecs(CamelModel):
    """A fueleconomy.gov record reduced to what the optimizer needs.

    Shaped so the frontend can merge it into a VehicleInput: `type` plus either
    (mpg, tank_gal) or (range_mi, battery_kwh).

    fueleconomy.gov has NO fuel-tank capacity, so for gas and hybrid vehicles
    `tank_gal` is always null: the client must ask the driver, pre-filling
    `suggested_tank_gal` (a rough guess from the vehicle class, not data).
    """
    id: int
    year: int
    make: str
    model: str
    description: str
    vehicle_class: str | None = None
    fuel_type: str
    # False when the planner cannot price this fuel (diesel, CNG, hydrogen...).
    # The other spec fields are then null and `warnings` says why.
    supported: bool
    type: Literal["gas", "hybrid", "ev"] | None = None
    mpg: float | None = None
    # Fuel grade the trip is priced on (gas, hybrid and diesel vehicles).
    fuel: Literal["regular", "midgrade", "premium", "diesel"] | None = None
    tank_gal: float | None = None
    needs_tank_size: bool = False
    suggested_tank_gal: float | None = None
    range_mi: float | None = None
    battery_kwh: float | None = None
    # True when battery_kwh was computed as range x EPA kWh/100mi. That is
    # energy drawn from the wall (includes charging losses), so it runs ~10%
    # above the real pack size, which is the right basis for cost per mile.
    battery_kwh_derived: bool = False
    warnings: list[str] = []
    source: Literal["fueleconomy.gov"] = "fueleconomy.gov"
