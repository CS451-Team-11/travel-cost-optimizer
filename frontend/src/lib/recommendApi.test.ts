import { describe, expect, it } from "vitest"
import { buildRequestBody, recommendStops, RecommendError } from "./recommendApi"
import type { RouteOption } from "../types"

const route: RouteOption = {
  id: "route-0",
  distance: 306,
  durationMinutes: 300,
  energyCost: 41.23,
  tollCost: 6,
  totalCost: 47.23,
  polyline: "abc",
  stops: [
    { id: "s1", type: "fuel", name: "Shell", location: "Mile 80", detail: "", mileMarker: 80 },
    { id: "s2", type: "charging", name: "Old plan", location: "Mile 200", detail: "" },
    { id: "t1", type: "toll", name: "Route tolls", location: "Along the route", detail: "" },
  ],
}

const input = {
  route,
  originLabel: "Los Angeles, CA",
  destinationLabel: "San Francisco, CA",
  passengers: 3,
  categories: ["scenic" as const, "parks" as const],
  note: "  traveling with a dog  ",
}

describe("buildRequestBody", () => {
  it("sends the route, trip details and preferences in the API's shape", () => {
    expect(buildRequestBody(input)).toEqual({
      polyline: "abc",
      distanceMi: 306,
      durationMin: 300,
      originLabel: "Los Angeles, CA",
      destinationLabel: "San Francisco, CA",
      passengers: 3,
      fuelStops: [{ name: "Shell", mileMarker: 80 }],
      categories: ["scenic", "parks"],
      note: "traveling with a dog",
    })
  })

  it("skips tolls and stops without a mile marker (older saved plans)", () => {
    const names = buildRequestBody(input).fuelStops.map((s) => s.name)
    expect(names).toEqual(["Shell"])
  })
})

describe("recommendStops", () => {
  it("refuses a route without a map path before calling the server", async () => {
    await expect(
      recommendStops({ ...input, route: { ...route, polyline: undefined } }),
    ).rejects.toBeInstanceOf(RecommendError)
  })
})
