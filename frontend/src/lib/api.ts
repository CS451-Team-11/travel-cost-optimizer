import type { CatalogItem, CatalogOption, CatalogVehicle, TripPlan } from "../types"
import { readStorage, removeStorage, STORAGE_KEYS, writeStorage } from "./storage"

export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000"
).replace(/\/$/, "")
const API = `${API_BASE_URL}/api/v1`

export interface ApiUser {
  id: number
  email: string
  name: string
}

export interface TripMember {
  userId: number
  name: string
  isOwner: boolean
}

export interface SplitMember extends TripMember {
  shareCents: number
  paidCents: number
  owedCents: number
}

export interface Split {
  tripId: number
  routeId: string
  totalCents: number
  driverId: number
  members: SplitMember[]
  transfers: { fromId: number; toId: number; amountCents: number }[]
}

interface ApiTrip {
  id: number
  name: string
  plan: Omit<TripPlan, "id" | "name" | "createdAt" | "draft">
  ownerId: number
  isOwner: boolean
  joinCode: string | null
  members: TripMember[]
  createdAt: string
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

// --- token -----------------------------------------------------------------

interface StoredAuth {
  token: string
  user: ApiUser
}

export const loadAuth = () => readStorage<StoredAuth | null>(STORAGE_KEYS.auth, null)
const saveAuth = (auth: StoredAuth) => writeStorage(STORAGE_KEYS.auth, auth)
export const clearAuth = () => removeStorage(STORAGE_KEYS.auth)

// Called when the server rejects the token (expired or revoked).
let onUnauthorized: () => void = () => {}
export const setUnauthorizedHandler = (fn: () => void) => {
  onUnauthorized = fn
}

// --- http ------------------------------------------------------------------

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = loadAuth()?.token
  let response: Response
  try {
    response = await fetch(`${API}${path}`, {
      ...init,
      headers: {
        ...(init.body ? { "Content-Type": "application/json" } : {}),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
    })
  } catch {
    throw new ApiError(0, "Can’t reach the server. Is the backend running?")
  }
  if (response.status === 204) return undefined as T
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    if (response.status === 401 && token) onUnauthorized()
    throw new ApiError(response.status, errorMessage(data) || "Something went wrong.")
  }
  return data as T
}

function errorMessage(data: unknown): string {
  const detail = (data as { detail?: unknown } | null)?.detail
  if (typeof detail === "string") return detail
  if (Array.isArray(detail)) {
    const first = detail[0] as { msg?: string } | undefined
    // pydantic prefixes custom validator messages with "Value error, "
    return first?.msg?.replace(/^Value error, /, "") ?? ""
  }
  return ""
}

const json = (body: unknown) => ({ method: "POST", body: JSON.stringify(body) })

// --- auth ------------------------------------------------------------------

async function authenticate(path: string, body: unknown): Promise<ApiUser> {
  const result = await request<{ accessToken: string; user: ApiUser }>(path, json(body))
  saveAuth({ token: result.accessToken, user: result.user })
  return result.user
}

export const login = (email: string, password: string) =>
  authenticate("/auth/login", { email, password })

export const register = (email: string, password: string, name: string) =>
  authenticate("/auth/register", { email, password, name })

export interface Profile {
  email: string
  firstName: string
  lastName: string | null
  bio: string | null
}

export const getProfile = () => request<Profile>("/auth/profile")

// Also refreshes the name kept in storage so the header updates after a reload.
export async function updateProfile(input: {
  firstName: string
  lastName: string
  bio: string
}): Promise<Profile> {
  const profile = await request<Profile>("/auth/profile", {
    method: "PUT",
    body: JSON.stringify(input),
  })
  const auth = loadAuth()
  if (auth) saveAuth({ ...auth, user: { ...auth.user, name: profile.firstName } })
  return profile
}

export const changePassword = (currentPassword: string, newPassword: string) =>
  request<void>("/auth/change-password", json({ currentPassword, newPassword }))

// --- trips -----------------------------------------------------------------

function toPlan(trip: ApiTrip): TripPlan {
  return {
    ...trip.plan,
    id: String(trip.id),
    name: trip.name,
    createdAt: trip.createdAt,
    draft: false,
    trip: {
      ...trip.plan.trip,
      passengers: Math.max(trip.plan.trip.passengers, trip.members.length),
    },
    isOwner: trip.isOwner,
    joinCode: trip.joinCode,
    members: trip.members,
  }
}

export const listTrips = async () =>
  (await request<ApiTrip[]>("/trips")).map(toPlan)

export const createTrip = async (plan: TripPlan) =>
  toPlan(await request<ApiTrip>("/trips", json({ plan })))

// Owner only: replace the saved plan (e.g. after adding a stop and recalculating).
export async function updateTrip(tripId: string, plan: TripPlan) {
  // Keep server-provided fields (members, join code) out of the stored plan JSON.
  const stored: TripPlan = { ...plan }
  delete stored.isOwner
  delete stored.joinCode
  delete stored.members
  return toPlan(
    await request<ApiTrip>(`/trips/${tripId}`, {
      method: "PUT",
      body: JSON.stringify({ plan: stored }),
    }),
  )
}

export const joinTrip = async (code: string) =>
  toPlan(await request<ApiTrip>("/trips/join", json({ code })))

export const regenerateJoinCode = async (tripId: string) =>
  toPlan(await request<ApiTrip>(`/trips/${tripId}/join-code`, { method: "POST" }))

export const getSplit = (tripId: string) =>
  request<Split>(`/trips/${tripId}/split`)

// Omit userId to mark your own share paid; the trip owner may pass a member's id.
export const markPaid = (tripId: string, userId?: number) =>
  request<Split>(`/trips/${tripId}/payments`, json({ userId: userId ?? null }))

// --- vehicle catalog (fueleconomy.gov via our backend) -----------------------

const qs = (params: Record<string, string>) =>
  `?${new URLSearchParams(params).toString()}`

export const listVehicleYears = () => request<CatalogItem[]>("/vehicles/years")

export const listVehicleMakes = (year: string) =>
  request<CatalogItem[]>(`/vehicles/makes${qs({ year })}`)

export const listVehicleModels = (year: string, make: string) =>
  request<CatalogItem[]>(`/vehicles/models${qs({ year, make })}`)

export const listVehicleOptions = (year: string, make: string, model: string) =>
  request<CatalogOption[]>(`/vehicles/options${qs({ year, make, model })}`)

export const getCatalogVehicle = (id: string | number) =>
  request<CatalogVehicle>(`/vehicles/${id}`)
