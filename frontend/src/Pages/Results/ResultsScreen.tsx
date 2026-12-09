import { useEffect, useRef, useState } from "react"
import { Navigate, useNavigate, useParams } from "react-router"
import { useAppState } from "../../AppState"
import { Button, Card, Icon, Title } from "../../components/ui"
import { Page, WizardShell } from "../../components/Layout"
import { optimizeTrip, type OptimizeProgress } from "../../lib/optimizeApi"
import type { Recommendation, RecommendResult } from "../../lib/recommendApi"
import { vehicleLabel } from "../../lib/format"
import { insertWaypoint, MAX_WAYPOINTS } from "../../lib/waypoints"
import type { RouteId, Waypoint } from "../../types"
import { CostBreakdown } from "./CostBreakdown"
import { CostSummary } from "./CostSummary"
import { RecommendedStops, type AddToTrip } from "./RecommendedStops"
import { RouteMap } from "./RouteMap"
import { RouteOptionPicker } from "./RouteOptionPicker"
import { StopsList } from "./StopsList"

export function ResultsScreen() {
  const { planId } = useParams()
  const {
    plans,
    plansLoaded,
    draft,
    selectRoute,
    setRoutes,
    savePlan,
    updateTrip,
    saveChanges,
  } = useAppState()
  const navigate = useNavigate()
  const saved = Boolean(planId)
  const plan = saved ? (plans.find((item) => item.id === planId) ?? null) : draft
  const routes = plan?.routes ?? []

  const [savedRouteId, setSavedRouteId] = useState<RouteId | null>(null)
  const [progress, setProgress] = useState<OptimizeProgress>({ stage: "queued", progress: 0 })
  const [failure, setFailure] = useState("")
  const [attempt, setAttempt] = useState(0)
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState("")
  // AI stop suggestions; shown on this screen only, never saved. They're kept
  // when the user adds one of them (so they can add another) and cleared when
  // they pick a different route.
  const [suggestions, setSuggestions] = useState<RecommendResult | null>(null)
  // Recalculating a saved trip after its stops change (owner only).
  const [editing, setEditing] = useState<OptimizeProgress | null>(null)
  const [editError, setEditError] = useState("")
  const editController = useRef<AbortController | null>(null)
  useEffect(() => () => editController.current?.abort(), [])

  const { trip: draftTrip, vehicle: draftVehicle } = draft
  const needsCalculation = !saved && routes.length === 0
  useEffect(() => {
    const specs = draftVehicle.specs
    const { originLat, originLng, destinationLat, destinationLng } = draftTrip
    if (
      !needsCalculation ||
      !specs ||
      originLat == null ||
      originLng == null ||
      destinationLat == null ||
      destinationLng == null
    )
      return
    const controller = new AbortController()
    // Deferred so React Strict Mode's mount/unmount/mount doesn't start two jobs.
    const timer = window.setTimeout(() => {
      setFailure("")
      setProgress({ stage: "queued", progress: 0 })
      optimizeTrip(
        { lat: originLat, lng: originLng },
        { lat: destinationLat, lng: destinationLng },
        specs,
        {
          signal: controller.signal,
          onProgress: setProgress,
          waypoints: draftTrip.waypoints ?? [],
          maxDetourMi: draftTrip.maxDetourMi,
        },
      )
        .then((result) => setRoutes(result.routes, result.recommendedRouteId))
        .catch((error: unknown) => {
          if (controller.signal.aborted) return
          setFailure(
            error instanceof Error ? error.message : "Something went wrong.",
          )
        })
    }, 0)
    return () => {
      window.clearTimeout(timer)
      controller.abort()
    }
  }, [needsCalculation, draftTrip, draftVehicle.specs, attempt, setRoutes])

  if (!plan && saved && !plansLoaded)
    return (
      <Page className="max-w-xl">
        <Card className="p-8 text-center text-sm text-muted-foreground">
          Loading your trip…
        </Card>
      </Page>
    )

  if (!plan)
    return (
      <Page className="max-w-xl">
        <Card className="p-8 text-center">
          <Icon name="map" className="mx-auto size-9 text-primary" />
          <div className="mt-4">
            <Title>Plan not found</Title>
          </div>
          <p className="mt-2 text-sm text-muted-foreground">
            This saved plan may no longer be available.
          </p>
          <Button className="mt-6" onClick={() => navigate("/dashboard")}>
            Back to dashboard
          </Button>
        </Card>
      </Page>
    )

  const { trip, vehicle } = plan
  const originPoint =
    trip.originLat != null && trip.originLng != null
      ? { lat: trip.originLat, lng: trip.originLng }
      : null
  const destinationPoint =
    trip.destinationLat != null && trip.destinationLng != null
      ? { lat: trip.destinationLat, lng: trip.destinationLng }
      : null

  if (!originPoint || !destinationPoint)
    return <Navigate to="/plans/new/trip" replace />
  if (!vehicle.specs) return <Navigate to="/plans/new/vehicle" replace />
  const selectedRouteId = saved
    ? (savedRouteId ?? plan.selectedRouteId)
    : plan.selectedRouteId
  const route = routes.find((item) => item.id === selectedRouteId) ?? routes[0]
  if (!route) {
    return (
      <WizardShell>
        <CalculationStatus
          progress={progress}
          failure={failure}
          onRetry={() => setAttempt((n) => n + 1)}
          onBack={() => navigate("/plans/new/vehicle")}
        />
      </WizardShell>
    )
  }
  const routeNumber = routes.indexOf(route) + 1
  const chooseRoute = (id: RouteId) => {
    if (id !== route.id) setSuggestions(null)
    if (saved) setSavedRouteId(id)
    else selectRoute(id)
  }
  const isEv = vehicle.specs.type === "ev"
  const specs = vehicle.specs
  const waypoints = trip.waypoints ?? []
  // The driver owns a saved trip; anyone can change their own unsaved draft.
  const canEdit = !saved || Boolean(plan.isOwner)

  /**
   * Changes the trip's stops and recalculates the routes. A draft clears its
   * routes and the effect above recalculates it. A saved trip is recalculated
   * here and only saved once that succeeds, so a failure leaves it unchanged.
   */
  const changeWaypoints = async (next: Waypoint[]) => {
    const nextTrip = { ...trip, waypoints: next }
    if (!saved) {
      updateTrip(nextTrip)
      return
    }
    editController.current?.abort()
    const controller = new AbortController()
    editController.current = controller
    setEditError("")
    setEditing({ stage: "queued", progress: 0 })
    try {
      const result = await optimizeTrip(originPoint, destinationPoint, specs, {
        signal: controller.signal,
        onProgress: setEditing,
        waypoints: next,
        maxDetourMi: trip.maxDetourMi,
      })
      await saveChanges({
        ...plan,
        trip: nextTrip,
        routes: result.routes,
        selectedRouteId: result.recommendedRouteId,
      })
      setSavedRouteId(null)
    } catch (error) {
      if (controller.signal.aborted) return
      setEditError(
        error instanceof Error
          ? `Your trip wasn’t changed: ${error.message}`
          : "Your trip wasn’t changed. Something went wrong.",
      )
    } finally {
      if (!controller.signal.aborted) setEditing(null)
    }
  }

  const addSuggestion = (rec: Recommendation) =>
    changeWaypoints(
      insertWaypoint(
        waypoints,
        {
          id: rec.id,
          label: rec.address ? `${rec.name}, ${rec.address}` : rec.name,
          lat: rec.lat,
          lng: rec.lng,
        },
        route.polyline,
      ),
    )

  const removeWaypoint = (index: number) => {
    const name = waypoints[index].label.split(",")[0]
    if (saved && !window.confirm(`Remove ${name} from this trip? The route will be recalculated.`))
      return
    changeWaypoints(waypoints.filter((_, i) => i !== index))
  }

  const sharedWithOthers = saved && (plan.members?.length ?? 0) > 1
  const addToTrip: AddToTrip = {
    onAdd: canEdit ? addSuggestion : undefined,
    addedIds: waypoints.map((w) => w.id),
    blockedReason:
      waypoints.length >= MAX_WAYPOINTS
        ? `Your trip already has ${MAX_WAYPOINTS} stops, the most it can have.`
        : undefined,
    notice: [
      routes.length > 1
        ? "Adding a stop recalculates your trip as a single route, since alternatives aren’t available with stops."
        : "Adding a stop recalculates your route and fuel stops.",
      sharedWithOthers ? "Everyone’s share of the cost will update." : "",
    ]
      .filter(Boolean)
      .join(" "),
  }

  if (editing)
    return (
      <Page>
        <CalculationStatus
          progress={editing}
          failure=""
          onRetry={() => {}}
          onBack={() => {}}
        />
      </Page>
    )
  const content = (
    <>
      <div className="mb-7 flex flex-col gap-5 md:flex-row md:items-end md:justify-between">
        <div>
          <div className="mb-2 text-xs font-bold uppercase tracking-widest text-primary">
            {saved ? "Saved travel plan" : "Your trip estimate"}
          </div>
          <Title size="hero">
            {trip.originLabel.split(",")[0]} to {trip.destinationLabel.split(",")[0]}
          </Title>
          <p className="mt-2 text-sm text-muted-foreground">
            {vehicleLabel(vehicle)} · {trip.passengers}{" "}
            {trip.passengers === 1 ? "passenger" : "passengers"}
          </p>
          {waypoints.length > 0 && (
            <div className="mt-2 flex flex-wrap items-center gap-1.5 text-sm text-muted-foreground">
              <span>Via</span>
              {waypoints.map((w, index) => (
                <span
                  key={w.id}
                  className="inline-flex items-center gap-1 rounded-full bg-muted py-0.5 pl-2.5 pr-1.5 text-xs font-semibold text-foreground"
                >
                  {w.label.split(",")[0]}
                  {canEdit ? (
                    <button
                      type="button"
                      aria-label={`Remove ${w.label.split(",")[0]}`}
                      onClick={() => removeWaypoint(index)}
                      className="flex size-4 items-center justify-center rounded-full text-muted-foreground hover:bg-rose-100 hover:text-rose-600"
                    >
                      ×
                    </button>
                  ) : (
                    <span className="w-1" />
                  )}
                </span>
              ))}
            </div>
          )}
        </div>
        <div className="flex flex-col gap-2 sm:flex-row">
          {saved ? (
            <>
              <Button variant="secondary" onClick={() => navigate("/dashboard")}>
                Back to dashboard
              </Button>
              <Button
                onClick={() => navigate(`/plans/${plan.id}/split`)}
              >
                <Icon name="people" className="size-4" />
                Split costs
              </Button>
            </>
          ) : (
            <>
              <Button
                variant="secondary"
                onClick={() => navigate("/plans/new/vehicle")}
              >
                Back to vehicle
              </Button>
              <Button
                disabled={saving}
                onClick={async () => {
                  setSaving(true)
                  setSaveError("")
                  try {
                    const result = await savePlan(routes)
                    if (result) navigate(`/plans/${result.id}`)
                  } catch (error) {
                    setSaveError(
                      error instanceof Error ? error.message : "Couldn’t save the plan.",
                    )
                  } finally {
                    setSaving(false)
                  }
                }}
              >
                <Icon name="check" className="size-4" />{" "}
                {saving ? "Saving…" : "Save plan"}
              </Button>
            </>
          )}
        </div>
      </div>

      {saveError && (
        <p role="alert" className="mb-4 text-sm font-semibold text-rose-600">
          {saveError}
        </p>
      )}
      {editError && (
        <p role="alert" className="mb-4 text-sm font-semibold text-rose-600">
          {editError}
        </p>
      )}

      <RouteOptionPicker
        routes={routes}
        selectedRouteId={route.id}
        onSelect={chooseRoute}
      />

      <div className="mt-5 grid gap-5 lg:grid-cols-[minmax(0,1.65fr)_minmax(19rem,0.75fr)]">
        <div className="space-y-5">
          <RouteMap
            origin={originPoint}
            destination={destinationPoint}
            originLabel={trip.originLabel}
            destinationLabel={trip.destinationLabel}
            polyline={route.polyline}
            stops={route.stops}
            recommendations={suggestions?.recommendations}
          />
          <CostSummary
            route={route}
            passengers={trip.passengers}
            isEv={isEv}
          />
          <CostBreakdown route={route} routeNumber={routeNumber} isEv={isEv} />
        </div>
        <div className="space-y-5">
          <StopsList stops={route.stops} />
          <RecommendedStops
            key={route.id}
            route={route}
            trip={trip}
            result={suggestions}
            onResult={setSuggestions}
            add={addToTrip}
          />
        </div>
      </div>
    </>
  )
  return saved ? <Page>{content}</Page> : <WizardShell>{content}</WizardShell>
}

const STAGE_LABELS: Record<OptimizeProgress["stage"], string> = {
  queued: "Getting started",
  routing: "Finding routes",
  pricing: "Checking prices at stations along each route",
  optimizing: "Planning the cheapest stops",
  done: "Almost there",
}

function CalculationStatus({
  progress,
  failure,
  onRetry,
  onBack,
}: {
  progress: OptimizeProgress
  failure: string
  onRetry: () => void
  onBack: () => void
}) {
  if (failure)
    return (
      <Card className="p-8 text-center">
        <Icon name="road" className="mx-auto size-9 text-rose-500" />
        <div className="mt-4">
          <Title>We couldn’t calculate this trip</Title>
        </div>
        <p role="alert" className="mt-2 text-sm text-muted-foreground">
          {failure}
        </p>
        <div className="mt-6 flex flex-col justify-center gap-2 sm:flex-row">
          <Button variant="secondary" onClick={onBack}>
            Back to vehicle
          </Button>
          <Button onClick={onRetry}>Try again</Button>
        </div>
      </Card>
    )
  return (
    <Card className="p-8 text-center">
      <Icon name="map" className="mx-auto size-9 text-primary" />
      <div className="mt-4">
        <Title>Calculating your trip</Title>
      </div>
      <p role="status" className="mt-2 text-sm text-muted-foreground">
        {STAGE_LABELS[progress.stage]}…
      </p>
      <div className="mx-auto mt-6 h-2 max-w-sm overflow-hidden rounded-full bg-muted">
        <div
          className="gradient-primary h-full rounded-full transition-all duration-500"
          style={{ width: `${Math.max(5, Math.round(progress.progress * 100))}%` }}
        />
      </div>
    </Card>
  )
}
