import { describe, expect, it } from "vitest"
import type { DraftVehicle } from "../types"
import { formatAge, formatDuration, formatMoney, priceAgeLabel, specsSummary, vehicleLabel } from "./format"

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

describe("specsSummary", () => {
  it("summarises gas specs, hiding plain regular", () => {
    expect(specsSummary({ type: "gas", mpg: 32, tankGal: 15.8 })).toBe("32 MPG · 15.8 gal tank")
    expect(specsSummary({ type: "gas", fuel: "regular", mpg: 32, tankGal: 15.8 })).toBe(
      "32 MPG · 15.8 gal tank",
    )
  })

  it("names premium, midgrade and diesel", () => {
    expect(specsSummary({ type: "gas", fuel: "premium", mpg: 26, tankGal: 15 })).toBe(
      "26 MPG · 15 gal tank · Premium",
    )
    expect(specsSummary({ type: "gas", fuel: "diesel", mpg: 14, tankGal: 34 })).toContain("Diesel")
  })

  it("summarises an EV", () => {
    expect(specsSummary({ type: "ev", rangeMi: 300, batteryKwh: 75 })).toBe(
      "300 mi range · 75 kWh battery",
    )
  })
})

describe("formatAge", () => {
  const now = Date.parse("2026-12-07T12:00:00Z")
  const ago = (ms: number) => new Date(now - ms).toISOString()
  const MIN = 60_000
  const HOUR = 60 * MIN

  it("reads naturally at each scale", () => {
    expect(formatAge(ago(20_000), now)).toBe("just now")
    expect(formatAge(ago(25 * MIN), now)).toBe("25 min ago")
    expect(formatAge(ago(3 * HOUR), now)).toBe("3 h ago")
    expect(formatAge(ago(47 * HOUR), now)).toBe("47 h ago")
    expect(formatAge(ago(5 * 24 * HOUR), now)).toBe("5 days ago")
  })

  it("never goes negative for a timestamp slightly in the future", () => {
    expect(formatAge(ago(-5 * MIN), now)).toBe("just now")
  })

  it("returns nothing for an unparseable date", () => {
    expect(formatAge("not a date", now)).toBe("")
  })
})

describe("priceAgeLabel", () => {
  const now = Date.parse("2026-12-07T12:00:00Z")
  const at = (hours: number) => new Date(now - hours * 3_600_000).toISOString()

  it("says when a live price was updated", () => {
    expect(priceAgeLabel({ priceUpdatedAt: at(3), priceSource: "live" }, now)).toBe(
      "price updated 3 h ago",
    )
  })

  it("calls an old price old", () => {
    expect(priceAgeLabel({ priceUpdatedAt: at(120), priceSource: "estimated" }, now)).toBe(
      "older price, updated 5 days ago",
    )
  })

  it("is empty when the station gave no timestamp", () => {
    expect(priceAgeLabel({ priceSource: "estimated" }, now)).toBe("")
  })
})
