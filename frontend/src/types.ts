
export type VehicleType = "gas" | "hybrid" | "ev"
// The fuel a gas, hybrid or diesel vehicle burns. Stops are only planned at
// stations that list a price for this fuel.
export type FuelGrade = "regular" | "midgrade" | "premium" | "diesel"
// needs_tank: the catalog gave MPG but has no tank size; the driver must confirm it.
// not_found: no vehicle/variant, or a fuel type we can't plan for (e.g. diesel).
// error: the vehicle database could not be reached.
export type LookupState =
  | "idle"
  | "searching"
  | "needs_tank"
  | "found"
  | "not_found"
  | "error"
  | "manual"
export type RouteId = string

export interface VehicleSelection {
  year: string
  make: string
  model: string
  variantId?: string // fueleconomy.gov vehicle id (engine/transmission variant)
}

// One dropdown entry from the vehicle catalog.
export interface CatalogItem {
  label: string
  value: string
}

export interface CatalogOption {
  id: number
  label: string
}

// A fueleconomy.gov record as returned by GET /vehicles/{id}.
export interface CatalogVehicle {
  id: number
  year: number
  make: string
  model: string
  description: string
  vehicleClass: string | null
  fuelType: string
  supported: boolean
  type: VehicleType | null
  mpg: number | null
  fuel: FuelGrade | null
  tankGal: number | null
  needsTankSize: boolean
  suggestedTankGal: number | null
  rangeMi: number | null
  batteryKwh: number | null
  batteryKwhDerived: boolean
  warnings: string[]
}

export interface VehicleSpecs {
  type: VehicleType
  fuel?: FuelGrade // omitted for EVs; the server treats a missing value as regular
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
  // For fuel and charging stops: when the station last reported its price.
  // Kept as a timestamp (not text) so its age is correct whenever it is viewed.
  priceUpdatedAt?: string
  priceSource?: "live" | "estimated"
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
  // Set when the cost rests on something other than prices paid on this route.
  priceNote?: string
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
