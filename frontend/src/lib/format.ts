import type { DraftVehicle } from "../types"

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
