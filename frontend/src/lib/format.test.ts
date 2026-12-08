import { describe, expect, it } from "vitest"
import { findVehicle } from "../mockData"
import type { DraftVehicle } from "../types"
import { formatDuration, formatMoney, vehicleLabel } from "./format"

const base: DraftVehicle = {
  year: "2023",
  make: "Toyota",
  model: "Camry",
  lookupState: "found",
  specs: { type: "gas", mpg: 32, tankGal: 15.8 },
}

describe("formatters", () => {
  it("formats durations as hours and minutes", () => {
    expect(formatDuration(0)).toBe("0h 0m")
    expect(formatDuration(95)).toBe("1h 35m")
    expect(formatDuration(300)).toBe("5h 0m")
  })

  it("formats money with two decimals", () => {
    expect(formatMoney(4)).toBe("$4.00")
    expect(formatMoney(12.345)).toBe("$12.35")
  })
})

describe("vehicleLabel", () => {
  it("uses year, make and model for catalog vehicles", () => {
    expect(vehicleLabel(base)).toBe("2023 Toyota Camry")
  })

  it("describes a custom gas vehicle by its MPG", () => {
    expect(
      vehicleLabel({
        ...base,
        year: "",
        make: "",
        model: "",
        lookupState: "manual",
        specs: { type: "gas", mpg: 10, tankGal: 40 },
      }),
    ).toBe("Custom vehicle (10 MPG)")
  })

  it("describes a custom EV by its range", () => {
    expect(
      vehicleLabel({
        ...base,
        lookupState: "manual",
        specs: { type: "ev", rangeMi: 300, batteryKwh: 75 },
      }),
    ).toBe("Custom EV (300 mi range)")
  })
})

describe("findVehicle", () => {
  it("finds an exact year/make/model match", () => {
    expect(findVehicle("2023", "Toyota", "Camry")).toEqual({
      type: "gas",
      mpg: 32,
      tankGal: 15.8,
    })
  })

  it("falls back to any year of the same make and model", () => {
    expect(findVehicle("2019", "Tesla", "Model 3")?.type).toBe("ev")
  })

  it("returns null for unknown vehicles", () => {
    expect(findVehicle("2023", "Nope", "Nothing")).toBeNull()
  })
})
