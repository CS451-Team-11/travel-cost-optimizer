import type { Waypoint } from "../types"

/** The optimizer accepts at most this many stops (OptimizeRequest.waypoints). */
export const MAX_WAYPOINTS = 5

type Point = [lat: number, lng: number]

/** Google encoded polyline (precision 5) -> [lat, lng] points. */
export function decodePolyline(encoded: string): Point[] {
  const points: Point[] = []
  let index = 0
  let lat = 0
  let lng = 0
  while (index < encoded.length) {
    const deltas: number[] = []
    for (let i = 0; i < 2; i++) {
      let shift = 0
      let result = 0
      let byte: number
      do {
        byte = encoded.charCodeAt(index++) - 63
        result |= (byte & 0x1f) << shift
        shift += 5
      } while (byte >= 0x20)
      deltas.push(result & 1 ? ~(result >> 1) : result >> 1)
    }
    lat += deltas[0]
    lng += deltas[1]
    points.push([lat / 1e5, lng / 1e5])
  }
  return points
}

function haversineMi(a: Point, b: Point) {
  const rad = Math.PI / 180
  const dLat = (b[0] - a[0]) * rad
  const dLng = (b[1] - a[1]) * rad
  const h =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(a[0] * rad) * Math.cos(b[0] * rad) * Math.sin(dLng / 2) ** 2
  return 3958.8 * 2 * Math.atan2(Math.sqrt(h), Math.sqrt(1 - h))
}

/** Miles from the start of the route to the route point nearest `here`. */
function mileAlong(points: Point[], cumulative: number[], here: Point) {
  let best = 0
  let bestDistance = Infinity
  points.forEach((p, i) => {
    const d = haversineMi(p, here)
    if (d < bestDistance) {
      bestDistance = d
      best = i
    }
  })
  return cumulative[best]
}

/**
 * Adds `stop` to the trip's waypoints in driving order. Waypoints are visited
 * in list order, so appending a stop that lies before an existing one would
 * make the route backtrack. Each waypoint is placed by where it falls along
 * the current route; without a route path the stop is appended.
 */
export function insertWaypoint(
  waypoints: Waypoint[],
  stop: Waypoint,
  polyline?: string,
): Waypoint[] {
  if (waypoints.some((w) => w.id === stop.id)) return waypoints
  const points = polyline ? decodePolyline(polyline) : []
  if (points.length < 2) return [...waypoints, stop]

  const cumulative = [0]
  for (let i = 1; i < points.length; i++)
    cumulative.push(cumulative[i - 1] + haversineMi(points[i - 1], points[i]))

  const mileOf = (w: Waypoint) => mileAlong(points, cumulative, [w.lat, w.lng])
  const stopMile = mileOf(stop)
  const at = waypoints.findIndex((w) => mileOf(w) > stopMile)
  return at === -1
    ? [...waypoints, stop]
    : [...waypoints.slice(0, at), stop, ...waypoints.slice(at)]
}
