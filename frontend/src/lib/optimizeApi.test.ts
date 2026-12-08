import { describe, expect, it } from "vitest"
import { toRouteOption } from "./optimizeApi"

const route = {
  id: "route-0",
  description: "I-5",
  distanceMi: 306.4,
  durationMin: 299.6,
  cost: { energy: 41.234, tolls: 6, total: 47.234 },
  polyline: "abc",
  tolls: [{ name: "Route tolls", cost: 6 }],
  stops: [
    {
      id: "s2",
      type: "fuel" as const,
      name: "Late stop",
      address: "",
      lat: 35,
      lng: -120,
      mileMarker: 200,
      price: 3.5,
      priceUnit: "gal" as const,
      amount: 5,
      cost: 17.5,
      detourMin: 0.4,
      priceSource: "estimated" as const,
    },
    {
      id: "s1",
      type: "fuel" as const,
      name: "Early stop",
      address: "",
      lat: 34.5,
      lng: -119,
      mileMarker: 80,
      price: 3.2,
      priceUnit: "gal" as const,
      amount: 8,
      cost: 25.6,
      detourMin: 3.2,
      priceSource: "live" as const,
    },
  ],
}

describe("toRouteOption", () => {
  const option = toRouteOption(route)

  it("rounds distance and duration and keeps the polyline", () => {
    expect(option.distance).toBe(306)
    expect(option.durationMinutes).toBe(300)
    expect(option.polyline).toBe("abc")
  })

  it("rounds costs to cents", () => {
    expect(option.energyCost).toBe(41.23)
    expect(option.tollCost).toBe(6)
    expect(option.totalCost).toBe(47.23)
  })

  it("orders energy stops by mile marker and appends tolls", () => {
    expect(option.stops.map((s) => s.id)).toEqual(["s1", "s2", "route-0-toll-1"])
    expect(option.stops[2].type).toBe("toll")
  })

  it("flags estimated prices and only shows detours of a minute or more", () => {
    expect(option.stops[0].detail).toContain("3 min detour")
    expect(option.stops[0].detail).not.toContain("estimated")
    expect(option.stops[1].detail).toContain("estimated price")
    expect(option.stops[1].detail).not.toContain("detour")
  })
})

describe("toRouteOption price details", () => {
  const stop = { ...route.stops[0], priceUpdatedAt: "2026-12-01T10:00:00Z" }

  it("keeps the price timestamp so its age is right whenever the plan is viewed", () => {
    const [mapped] = toRouteOption({ ...route, stops: [stop] }).stops
    expect(mapped.priceUpdatedAt).toBe("2026-12-01T10:00:00Z")
    expect(mapped.priceSource).toBe("estimated")
  })

  it("does not also label a dated old price as an estimate", () => {
    const [mapped] = toRouteOption({ ...route, stops: [stop] }).stops
    expect(mapped.detail).not.toContain("estimated price")
  })

  it("still labels an undated estimate", () => {
    const [mapped] = toRouteOption({ ...route, stops: [{ ...stop, priceUpdatedAt: null }] }).stops
    expect(mapped.detail).toContain("estimated price")
    expect(mapped).not.toHaveProperty("priceUpdatedAt")
  })

  it("passes the price note through, only when there is one", () => {
    expect(toRouteOption({ ...route, priceNote: "Priced at $3.40/gal." }).priceNote).toBe(
      "Priced at $3.40/gal.",
    )
    expect(toRouteOption({ ...route, priceNote: null })).not.toHaveProperty("priceNote")
    expect(toRouteOption(route)).not.toHaveProperty("priceNote")
  })
})
