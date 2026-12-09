import { WizardShell } from "../components/Layout"
import { useState, type SubmitEvent } from "react"
import { useNavigate } from "react-router"
import { Card, Button, Title, Icon, SelectField } from "../components/ui"
import { PlaceAutocompleteField, type PlaceSelection } from "../components/PlaceAutocompleteField"
import { useAppState } from "../AppState"
import type { TripPlan } from "../types"
import { MAX_WAYPOINTS } from "../lib/waypoints"


const DETOUR_OPTIONS = [
  { value: "4", label: "Up to 4 miles (stay close to the route)" },
  { value: "8", label: "Up to 8 miles (recommended)" },
  { value: "12", label: "Up to 12 miles" },
  { value: "20", label: "Up to 20 miles (hunt for the lowest price)" },
]

export function TripDetailsScreen() {

  const navigate = useNavigate()
  const { draft, updateTrip, startNewPlan } = useAppState()
  const [trip, setTrip] = useState<TripPlan>(draft)
  const [submitted, setSubmitted] = useState(false)
  const sameCity = Boolean(
    trip.trip.originId && trip.trip.originId === trip.trip.destinationId,
  )
  const valid = Boolean(
    trip.trip.originId && trip.trip.destinationId && !sameCity,
  )

  const travelers = trip.trip.passengers
  const setTravelers = (count: number) =>
    setTrip((current) => ({
      ...current,
      trip: { ...current.trip, passengers: Math.min(5, Math.max(1, count)) },
    }))

  const waypoints = trip.trip.waypoints ?? []
  const [waypointKey, setWaypointKey] = useState(0) // remounting clears the "add a stop" field
  const addWaypoint = (place: PlaceSelection | null) => {
    if (!place) return
    const taken = [trip.trip.originId, trip.trip.destinationId, ...waypoints.map((w) => w.id)]
    if (!taken.includes(place.placeId))
      setTrip((current) => ({
        ...current,
        trip: {
          ...current.trip,
          waypoints: [
            ...(current.trip.waypoints ?? []),
            { id: place.placeId, label: place.label, lat: place.lat, lng: place.lng },
          ].slice(0, MAX_WAYPOINTS),
        },
      }))
    setWaypointKey((key) => key + 1)
  }
  const removeWaypoint = (index: number) =>
    setTrip((current) => ({
      ...current,
      trip: {
        ...current.trip,
        waypoints: (current.trip.waypoints ?? []).filter((_, i) => i !== index),
      },
    }))

  const setPlace = (
    field: "origin" | "destination",
    place: PlaceSelection | null,
  ) =>
    setTrip((current) => ({
      ...current,
      trip: {
        ...current.trip,
        [`${field}Id`]: place?.placeId ?? "",
        [`${field}Label`]: place?.label ?? "",
        [`${field}Lat`]: place?.lat ?? null,
        [`${field}Lng`]: place?.lng ?? null,
      },
    }))

  const next = (event: SubmitEvent) => {
    event.preventDefault()
    setSubmitted(true)
    if (!valid) return
    updateTrip(trip.trip)
    navigate("/plans/new/vehicle")
  }

  return (
    <WizardShell>
      <Card className="overflow-hidden">
        <div className="border-b border-border p-6 sm:p-8">
          <Title>Where are you heading?</Title>
          <p className="mt-2 text-sm leading-6 text-muted-foreground">
            Choose your route and how many are coming along. You can refine the route
            after we calculate it.
          </p>
        </div>
        <form onSubmit={next} noValidate>
          <div className="space-y-6 p-6 sm:p-8">
            <div className="grid items-end gap-3 md:grid-cols-2">
              <PlaceAutocompleteField
                label="Enter start location..."
                value={
                  trip.trip.originId
                    ? {
                        placeId: trip.trip.originId,
                        label: trip.trip.originLabel,
                        lat: trip.trip.originLat ?? 0,
                        lng: trip.trip.originLng ?? 0,
                      }
                    : null
                }
                onSelect={(place) => setPlace("origin", place)}
                error={submitted && !trip.trip.originId ? "Choose a starting location" : ""}
              />

              <PlaceAutocompleteField
                label="Enter destination location..."
                value={
                  trip.trip.destinationId
                    ? {
                        placeId: trip.trip.destinationId,
                        label: trip.trip.destinationLabel,
                        lat: trip.trip.destinationLat ?? 0,
                        lng: trip.trip.destinationLng ?? 0,
                      }
                    : null
                }
                onSelect={(place) => setPlace("destination", place)}
                error={
                  submitted && !trip.trip.destinationId
                    ? "Choose a destination"
                    : sameCity && submitted
                      ? "Destination must differ from the start"
                      : ""
                }
              />
            </div>
            <div className="space-y-3">
              <div>
                <div className="text-sm font-semibold text-foreground">
                  Stops along the way (optional)
                </div>
                <p className="mt-1 text-xs text-muted-foreground">
                  Add up to {MAX_WAYPOINTS} places you want to visit, in order.
                  Route alternatives aren’t compared when you add stops.
                </p>
              </div>
              {waypoints.length > 0 && (
                <ol className="space-y-2">
                  {waypoints.map((w, index) => (
                    <li
                      key={w.id}
                      className="flex items-center gap-3 rounded-xl border border-border bg-white px-4 py-2.5 text-sm"
                    >
                      <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-indigo-50 text-xs font-extrabold text-primary">
                        {index + 1}
                      </span>
                      <span className="min-w-0 flex-1 truncate font-medium">
                        {w.label}
                      </span>
                      <Button
                        type="button"
                        variant="ghost"
                        className="min-h-8 px-2 py-1"
                        aria-label={`Remove stop ${index + 1}`}
                        onClick={() => removeWaypoint(index)}
                      >
                        Remove
                      </Button>
                    </li>
                  ))}
                </ol>
              )}
              {waypoints.length < MAX_WAYPOINTS && (
                <PlaceAutocompleteField
                  key={waypointKey}
                  label="Add a stop…"
                  value={null}
                  onSelect={addWaypoint}
                />
              )}
            </div>

            <SelectField
              label="How far will you detour for cheaper fuel?"
              placeholder="Choose a distance"
              value={String(trip.trip.maxDetourMi ?? 8)}
              options={DETOUR_OPTIONS}
              onChange={(event) =>
                setTrip((current) => ({
                  ...current,
                  trip: { ...current.trip, maxDetourMi: Number(event.target.value) },
                }))
              }
            />

            <fieldset className="space-y-3">
              <legend className="text-sm font-semibold text-foreground">
                How many travelers?
              </legend>
              <p className="text-xs text-muted-foreground">
                You’re included (up to 5). This sets the per-person estimate.
                After you save, share the trip code so friends can join and
                split the cost.
              </p>
              <div className="flex items-center gap-4">
                <Button
                  type="button"
                  variant="secondary"
                  aria-label="Fewer travelers"
                  disabled={travelers <= 1}
                  onClick={() => setTravelers(travelers - 1)}
                >
                  −
                </Button>
                <span className="min-w-24 text-center text-sm font-bold text-foreground">
                  {travelers} {travelers === 1 ? "traveler" : "travelers"}
                </span>
                <Button
                  type="button"
                  variant="secondary"
                  aria-label="More travelers"
                  disabled={travelers >= 5}
                  onClick={() => setTravelers(travelers + 1)}
                >
                  <Icon name="plus" className="size-4" />
                </Button>
              </div>
            </fieldset>
          </div>
          <div className="flex flex-col-reverse gap-3 border-t border-border bg-slate-50/70 p-5 sm:flex-row sm:justify-between">
            <Button
              type="button"
              variant="ghost"
              onClick={() => {
                startNewPlan()
                navigate("/dashboard")
              }}
            >
              Cancel
            </Button>
            <Button type="submit">
              Continue to vehicle <Icon name="arrow" className="size-4" />
            </Button>
          </div>
        </form>
      </Card>
    </WizardShell>
  )
}