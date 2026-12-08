import type { RouteOption } from "../types"
import { wait } from "./optimizeApi"

const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000"
).replace(/\/$/, "")
const RECOMMENDATIONS_URL = `${API_BASE_URL}/api/v1/recommendations`
const POLL_INTERVAL_MS = 1500
const TIMEOUT_MS = 3 * 60 * 1000

export type RecommendCategory = "scenic" | "parks" | "overnight"

export const CATEGORY_LABELS: Record<RecommendCategory, string> = {
  scenic: "Scenic & attractions",
  parks: "Parks & rest",
  overnight: "Overnight stay",
}

export interface Recommendation {
  id: string
  category: RecommendCategory
  name: string
  address: string
  lat: number
  lng: number
  mileMarker: number
  hoursIn: number
  detourMi: number
  detourMin: number
  rating: number | null
  userRatingCount: number | null
  reason: string
}

export interface RecommendResult {
  summary: string
  recommendations: Recommendation[]
}

interface ApiJob {
  id: string
  status: "queued" | "running" | "succeeded" | "failed"
  progress: number
  result: RecommendResult | null
  error: { code: string; message: string } | null
}

export class RecommendError extends Error {
  code: string
  constructor(code: string, message: string) {
    super(message)
    this.code = code
  }
}

async function request(url: string, init: RequestInit): Promise<ApiJob> {
  let response: Response
  try {
    response = await fetch(url, init)
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error
    throw new RecommendError(
      "network_error",
      "Couldn’t reach the server. Check that the backend is running.",
    )
  }
  if (response.status === 503)
    throw new RecommendError(
      "not_configured",
      "Stop recommendations aren’t set up on this server yet.",
    )
  if (!response.ok)
    throw new RecommendError("request_failed", "The server couldn’t process this request.")
  return response.json()
}

export interface RecommendInput {
  route: RouteOption
  originLabel: string
  destinationLabel: string
  passengers: number
  categories: RecommendCategory[]
  note: string
}

export function buildRequestBody({
  route,
  originLabel,
  destinationLabel,
  passengers,
  categories,
  note,
}: RecommendInput) {
  return {
    polyline: route.polyline,
    distanceMi: route.distance,
    durationMin: route.durationMinutes,
    originLabel,
    destinationLabel,
    passengers,
    fuelStops: route.stops
      .filter((s) => (s.type === "fuel" || s.type === "charging") && s.mileMarker != null)
      .map((s) => ({ name: s.name, mileMarker: s.mileMarker })),
    categories,
    note: note.trim(),
  }
}

/**
 * Starts an AI recommendation job for one route and polls it until it
 * finishes. Rejects with a RecommendError or an AbortError (cancelled).
 */
export async function recommendStops(
  input: RecommendInput,
  {
    signal,
    onProgress,
  }: { signal?: AbortSignal; onProgress?: (progress: number) => void } = {},
): Promise<RecommendResult> {
  if (!input.route.polyline)
    throw new RecommendError("no_route", "This route has no map path to search along.")

  let job = await request(RECOMMENDATIONS_URL, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(buildRequestBody(input)),
    signal,
  })
  const jobUrl = `${RECOMMENDATIONS_URL}/${job.id}`
  const deadline = Date.now() + TIMEOUT_MS

  for (;;) {
    onProgress?.(job.progress)
    if (job.status === "failed")
      throw new RecommendError(
        job.error?.code ?? "internal_error",
        job.error?.message ?? "Something went wrong.",
      )
    if (job.status === "succeeded" && job.result) return job.result
    if (Date.now() > deadline)
      throw new RecommendError("timeout", "This is taking longer than expected.")
    await wait(POLL_INTERVAL_MS, signal)
    job = await request(jobUrl, { signal })
  }
}
