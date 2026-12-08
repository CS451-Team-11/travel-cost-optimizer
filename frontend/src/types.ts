
export type VehicleType = "gas" | "hybrid" | "ev"
export type LookupState = "idle" | "searching" | "found" | "not_found" | "manual"
export type RouteId = string

export interface VehicleSelection {
  year: string
  make: string
  model: string
}

export interface VehicleSpecs {
  type: VehicleType
  mpg?: number
  rangeMi?: number
  tankGal?: number
  batteryKwh?: number
}

export interface DraftVehicle extends VehicleSelection {
  lookupState: LookupState
  specs: VehicleSpecs | null
}

export interface Waypoint {
  id: string
  label: string
  lat: number
  lng: number
}

export interface TripDetails {
  originId: string
  originLabel: string
  originLat: number | null
  originLng: number | null
  destinationId: string
  destinationLabel: string
  destinationLat: number | null
  destinationLng: number | null
  passengers: number
  waypoints: Waypoint[] // stops the driver wants to make, in order
  maxDetourMi: number // round-trip miles a fuel stop may add
}

export interface RouteStop {
  id: string
  type: "fuel" | "charging" | "rest" | "toll"
  name: string
  location: string
  detail: string
  lat?: number
  lng?: number
  mileMarker?: number // fuel/charging stops; missing on plans saved before it existed
}

export interface RouteOption {
  id: RouteId
  distance: number
  durationMinutes: number
  energyCost: number
  tollCost: number
  totalCost: number
  polyline?: string
  stops: RouteStop[]
}

export interface TripPlan {
  version: 1
  id: string
  name: string
  createdAt: string
  draft: boolean
  trip: TripDetails
  vehicle: DraftVehicle
  routes: RouteOption[]
  selectedRouteId: RouteId
  // Set by the server for saved trips.
  isOwner?: boolean
  joinCode?: string | null // only the owner receives it
  members?: { userId: number; name: string; isOwner: boolean }[]
}

export interface City {
  id: string
  label: string
  latitude: number
  longitude: number
  gasPrice: number
  evRate: number
}
