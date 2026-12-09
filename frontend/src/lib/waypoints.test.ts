import { describe, expect, it } from "vitest"
import { decodePolyline, insertWaypoint } from "./waypoints"
import type { Waypoint } from "../types"

// Same algorithm as the backend's encode_polyline (Google, precision 5).
function encode(points: [number, number][]) {
  const value = (v: number) => {
    let n = v < 0 ? ~(v << 1) : v << 1
    let out = ""
    while (n >= 0x20) {
      out += String.fromCharCode((0x20 | (n & 0x1f)) + 63)
      n >>= 5
    }
    return out + String.fromCharCode(n + 63)
  }
  let prevLat = 0
  let prevLng = 0
  return points
    .map(([lat, lng]) => {
      const la = Math.round(lat * 1e5)
      const ln = Math.round(lng * 1e5)
      const s = value(la - prevLat) + value(ln - prevLng)
      prevLat = la
      prevLng = ln
      return s
    })
    .join("")
}

// A straight route from (34, -118) to (37, -122), one point per 10%.
const line: [number, number][] = Array.from({ length: 11 }, (_, i) => [
  34 + (3 * i) / 10,
  -118 - (4 * i) / 10,
])
const polyline = encode(line)

const at = (id: string, i: number): Waypoint => ({
  id,
  label: id,
  lat: line[i][0],
  lng: line[i][1],
})

describe("decodePolyline", () => {
  it("round-trips the Google encoding", () => {
    const decoded = decodePolyline(polyline)
    expect(decoded).toHaveLength(11)
    expect(decoded[3][0]).toBeCloseTo(34.9, 5)
    expect(decoded[3][1]).toBeCloseTo(-119.2, 5)
  })
})

describe("insertWaypoint", () => {
  it("puts the new stop in driving order", () => {
    const existing = [at("early", 2), at("late", 8)]
    const ids = insertWaypoint(existing, at("middle", 5), polyline).map((w) => w.id)
    expect(ids).toEqual(["early", "middle", "late"])
  })

  it("goes first or last when it falls before or after every stop", () => {
    const existing = [at("middle", 5)]
    expect(insertWaypoint(existing, at("start", 1), polyline).map((w) => w.id)).toEqual([
      "start",
      "middle",
    ])
    expect(insertWaypoint(existing, at("end", 9), polyline).map((w) => w.id)).toEqual([
      "middle",
      "end",
    ])
  })

  it("ignores a stop that is already in the trip", () => {
    const existing = [at("a", 2)]
    expect(insertWaypoint(existing, at("a", 2), polyline)).toBe(existing)
  })

  it("appends when the route has no path", () => {
    const ids = insertWaypoint([at("late", 8)], at("early", 2)).map((w) => w.id)
    expect(ids).toEqual(["late", "early"])
  })
})
