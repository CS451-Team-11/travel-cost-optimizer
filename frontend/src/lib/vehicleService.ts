import type { CatalogVehicle, FuelGrade, VehicleSpecs } from "../types"

// Same sanity range as the manual form.
export const TANK_LIMITS = [1, 100] as const

// Returns an error message, or null if the tank size is acceptable.
export function validateTank(raw: string): string | null {
  const value = Number(raw)
  if (!raw.trim() || !Number.isFinite(value)) return "Enter a number."
  if (value < TANK_LIMITS[0] || value > TANK_LIMITS[1])
    return `Enter a value between ${TANK_LIMITS[0]} and ${TANK_LIMITS[1]}.`
  return null
}

// Fuel grades a vehicle can be switched between. A gasoline vehicle can use any
// gasoline grade (an owner may know regular is fine for a "premium" car); a
// diesel vehicle can only use diesel.
export function fuelChoices(fuel: FuelGrade | null | undefined): FuelGrade[] {
  return fuel === "diesel" ? ["diesel"] : ["regular", "midgrade", "premium"]
}

// Turns a catalog record into the specs the optimizer needs. Gas and hybrid
// vehicles also need the tank size, which fueleconomy.gov doesn't have, so the
// driver's confirmed value must be passed in. Returns null if anything needed
// is missing; callers must never fill the gap with a made-up default.
export function toSpecs(
  vehicle: CatalogVehicle,
  tankGal?: number,
  fuel?: FuelGrade,
): VehicleSpecs | null {
  if (!vehicle.supported || !vehicle.type) return null
  if (vehicle.type === "ev") {
    if (vehicle.rangeMi == null || vehicle.batteryKwh == null) return null
    return { type: "ev", rangeMi: vehicle.rangeMi, batteryKwh: vehicle.batteryKwh }
  }
  const tank = tankGal ?? vehicle.tankGal ?? undefined
  if (vehicle.mpg == null || tank == null) return null
  return {
    type: vehicle.type,
    fuel: fuel ?? vehicle.fuel ?? "regular",
    mpg: vehicle.mpg,
    tankGal: tank,
  }
}
