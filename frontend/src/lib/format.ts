import type { DraftVehicle, FuelGrade, RouteStop, VehicleSpecs } from "../types"

export function formatDuration(minutes: number) {
  const hours = Math.floor(minutes / 60)
  const remainder = minutes % 60
  return `${hours}h ${remainder}m`
}

export function formatMoney(value: number) {
  return `$${value.toFixed(2)}`
}

export function vehicleLabel({ year, make, model, lookupState, specs }: DraftVehicle) {
  if (lookupState === "manual" && specs)
    return specs.type === "ev"
      ? `Custom EV (${specs.rangeMi} mi range)`
      : `Custom vehicle (${specs.mpg} MPG)`
  return `${year} ${make} ${model}`
}

export const FUEL_LABELS: Record<FuelGrade, string> = {
  regular: "Regular",
  midgrade: "Midgrade",
  premium: "Premium",
  diesel: "Diesel",
}

// "32 MPG · 15.8 gal tank", plus the fuel when it isn't plain regular.
export function specsSummary(specs: VehicleSpecs) {
  if (specs.type === "ev")
    return `${specs.rangeMi} mi range · ${specs.batteryKwh} kWh battery`
  const base = `${specs.mpg} MPG · ${specs.tankGal} gal tank`
  return specs.fuel && specs.fuel !== "regular"
    ? `${base} · ${FUEL_LABELS[specs.fuel]}`
    : base
}

// How long ago an ISO timestamp was, e.g. "just now", "3 h ago", "5 days ago".
export function formatAge(iso: string, now: number = Date.now()) {
  const then = Date.parse(iso)
  if (!Number.isFinite(then)) return ""
  const minutes = Math.max(0, Math.round((now - then) / 60000))
  if (minutes < 1) return "just now"
  if (minutes < 60) return `${minutes} min ago`
  const hours = Math.round(minutes / 60)
  if (hours < 48) return `${hours} h ago`
  return `${Math.round(hours / 24)} days ago`
}

// Age line for a fuel stop's price; empty when the station gave no timestamp.
export function priceAgeLabel(
  stop: Pick<RouteStop, "priceUpdatedAt" | "priceSource">,
  now: number = Date.now(),
) {
  if (!stop.priceUpdatedAt) return ""
  const age = formatAge(stop.priceUpdatedAt, now)
  if (!age) return ""
  return stop.priceSource === "estimated"
    ? `older price, updated ${age}`
    : `price updated ${age}`
}
