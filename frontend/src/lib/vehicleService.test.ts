import { describe, expect, it } from "vitest"
import type { CatalogVehicle } from "../types"
import { fuelChoices, toSpecs, validateTank } from "./vehicleService"

const gas: CatalogVehicle = {
  id: 1, year: 2023, make: "Toyota", model: "Camry", description: "",
  vehicleClass: "Midsize Cars", fuelType: "Regular Gasoline", supported: true,
  type: "gas", mpg: 32, fuel: "regular", tankGal: null, needsTankSize: true, suggestedTankGal: 16,
  rangeMi: null, batteryKwh: null, batteryKwhDerived: false, warnings: [],
}
const ev: CatalogVehicle = {
  ...gas, id: 2, fuelType: "Electricity", type: "ev", mpg: null,
  needsTankSize: false, suggestedTankGal: null, rangeMi: 341, batteryKwh: 88.7,
}

describe("toSpecs", () => {
  it("needs the driver's tank size for gas vehicles; never guesses one", () => {
    expect(toSpecs(gas)).toBeNull()
    expect(toSpecs(gas, 15.8)).toEqual({
      type: "gas", fuel: "regular", mpg: 32, tankGal: 15.8,
    })
  })

  it("keeps the hybrid type", () => {
    expect(toSpecs({ ...gas, type: "hybrid" }, 11)?.type).toBe("hybrid")
  })

  it("carries the catalog fuel through, and lets the driver override it", () => {
    const premium = { ...gas, fuel: "premium" as const }
    expect(toSpecs(premium, 16)?.fuel).toBe("premium")
    expect(toSpecs(premium, 16, "regular")?.fuel).toBe("regular")
    expect(toSpecs({ ...gas, fuel: "diesel" }, 26)?.fuel).toBe("diesel")
  })

  it("defaults to regular when the catalog gives no fuel", () => {
    expect(toSpecs({ ...gas, fuel: null }, 15)?.fuel).toBe("regular")
  })

  it("leaves fuel off EV specs", () => {
    expect(toSpecs(ev)).not.toHaveProperty("fuel")
  })

  it("builds EV specs without a tank", () => {
    expect(toSpecs(ev)).toEqual({ type: "ev", rangeMi: 341, batteryKwh: 88.7 })
  })

  it("returns null for unsupported fuels and incomplete records", () => {
    expect(toSpecs({ ...gas, supported: false, type: null }, 20)).toBeNull()
    expect(toSpecs({ ...ev, rangeMi: null })).toBeNull()
    expect(toSpecs({ ...gas, mpg: null }, 15)).toBeNull()
  })
})

describe("validateTank", () => {
  it("accepts a sensible size", () => expect(validateTank("15.8")).toBeNull())
  it.each(["", "abc", "0", "101"])("rejects %j", (v) =>
    expect(validateTank(v)).not.toBeNull(),
  )
})

describe("fuelChoices", () => {
  it("lets a gasoline vehicle pick any gasoline grade", () => {
    expect(fuelChoices("premium")).toEqual(["regular", "midgrade", "premium"])
    expect(fuelChoices(null)).toEqual(["regular", "midgrade", "premium"])
  })

  it("keeps a diesel vehicle on diesel", () => {
    expect(fuelChoices("diesel")).toEqual(["diesel"])
  })
})
