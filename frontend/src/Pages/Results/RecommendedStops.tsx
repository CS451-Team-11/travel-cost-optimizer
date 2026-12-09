import { useEffect, useRef, useState } from "react"
import { Button, Card, Icon, SectionTitle, TextField } from "../../components/ui"
import {
  CATEGORY_LABELS,
  recommendStops,
  type Recommendation,
  type RecommendCategory,
  type RecommendResult,
} from "../../lib/recommendApi"
import type { RouteOption, TripDetails } from "../../types"

const CATEGORIES: RecommendCategory[] = ["scenic", "parks", "overnight"]
const OVERNIGHT_AFTER_MIN = 9 * 60

const categoryStyles = {
  scenic: { icon: "map", tone: "bg-violet-50 text-violet-600" },
  parks: { icon: "pin", tone: "bg-emerald-50 text-emerald-600" },
  overnight: { icon: "bed", tone: "bg-sky-50 text-sky-600" },
} as const

function formatHoursIn(hours: number) {
  if (hours < 1) return `${Math.max(1, Math.round(hours * 60))} min in`
  return `~${hours.toFixed(1)} h in`
}

/** How (and whether) the user can add a suggestion to their trip. */
export interface AddToTrip {
  onAdd?: (rec: Recommendation) => void // missing: this user can't change the trip
  addedIds: string[] // place ids already in the trip as waypoints
  blockedReason?: string // e.g. the trip already has the maximum number of stops
  notice?: string // what adding a stop will do to the trip
}

/**
 * AI-suggested stops for the selected route. Suggestions live only on this
 * screen (they aren't saved with the trip); the parent holds them so the map
 * can show them too. A suggestion the user adds becomes a trip waypoint.
 */
export function RecommendedStops({
  route,
  trip,
  result,
  onResult,
  add,
}: {
  route: RouteOption
  trip: TripDetails
  result: RecommendResult | null
  onResult: (result: RecommendResult | null) => void
  add: AddToTrip
}) {
  const [categories, setCategories] = useState<RecommendCategory[]>(() =>
    route.durationMinutes > OVERNIGHT_AFTER_MIN
      ? ["scenic", "parks", "overnight"]
      : ["scenic", "parks"],
  )
  const [note, setNote] = useState("")
  const [loading, setLoading] = useState(false)
  const [progress, setProgress] = useState(0)
  const [error, setError] = useState("")
  const controller = useRef<AbortController | null>(null)

  useEffect(() => () => controller.current?.abort(), [])

  const toggle = (category: RecommendCategory) =>
    setCategories((current) =>
      current.includes(category)
        ? current.filter((c) => c !== category)
        : CATEGORIES.filter((c) => c === category || current.includes(c)),
    )

  const start = async () => {
    controller.current?.abort()
    const abort = new AbortController()
    controller.current = abort
    setLoading(true)
    setError("")
    setProgress(0)
    try {
      const found = await recommendStops(
        {
          route,
          originLabel: trip.originLabel,
          destinationLabel: trip.destinationLabel,
          passengers: trip.passengers,
          categories,
          note,
        },
        { signal: abort.signal, onProgress: setProgress },
      )
      onResult(found)
    } catch (err) {
      if (abort.signal.aborted) return
      setError(err instanceof Error ? err.message : "Something went wrong.")
    } finally {
      if (!abort.signal.aborted) setLoading(false)
    }
  }

  return (
    <Card className="p-5">
      <div className="flex items-center justify-between">
        <SectionTitle>Recommended stops</SectionTitle>
        <span className="inline-flex items-center gap-1 rounded-full bg-violet-50 px-2.5 py-1 text-xs font-bold text-violet-600">
          <Icon name="sparkle" className="size-3.5" />
          AI
        </span>
      </div>

      {result ? (
        <RecommendationList result={result} add={add} onReset={() => onResult(null)} />
      ) : loading ? (
        <div className="mt-4 rounded-2xl border border-dashed border-border p-6 text-center">
          <Icon name="sparkle" className="mx-auto size-7 text-violet-500" />
          <p role="status" className="mt-3 text-sm font-semibold">
            Searching along your route…
          </p>
          <p className="mt-1 text-xs text-muted-foreground">This usually takes under a minute.</p>
          <div className="mx-auto mt-4 h-2 max-w-48 overflow-hidden rounded-full bg-muted">
            <div
              className="h-full rounded-full bg-violet-500 transition-all duration-500"
              style={{ width: `${Math.max(5, Math.round(progress * 100))}%` }}
            />
          </div>
        </div>
      ) : (
        <div className="mt-4 space-y-4">
          <p className="text-sm text-muted-foreground">
            Get suggestions for places worth stopping at along this route.
          </p>
          <div role="group" aria-label="What are you interested in?" className="flex flex-wrap gap-2">
            {CATEGORIES.map((category) => {
              const on = categories.includes(category)
              return (
                <button
                  key={category}
                  type="button"
                  aria-pressed={on}
                  onClick={() => toggle(category)}
                  className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-semibold transition ${
                    on
                      ? "border-primary bg-indigo-50 text-primary"
                      : "border-border text-muted-foreground hover:border-indigo-200"
                  }`}
                >
                  <Icon name={categoryStyles[category].icon} className="size-3.5" />
                  {CATEGORY_LABELS[category]}
                </button>
              )
            })}
          </div>
          <TextField
            label="Anything we should know? (optional)"
            placeholder="e.g. traveling with a dog, love short hikes"
            maxLength={300}
            value={note}
            onChange={(event) => setNote(event.target.value)}
          />
          {error && (
            <p role="alert" className="text-sm font-semibold text-rose-600">
              {error}
            </p>
          )}
          <Button
            className="w-full"
            disabled={categories.length === 0 || !route.polyline}
            onClick={start}
          >
            <Icon name="sparkle" className="size-4" />
            Suggest stops
          </Button>
        </div>
      )}
    </Card>
  )
}

function RecommendationList({
  result,
  add,
  onReset,
}: {
  result: RecommendResult
  add: AddToTrip
  onReset: () => void
}) {
  return (
    <div className="mt-4">
      {result.summary && <p className="text-sm text-muted-foreground">{result.summary}</p>}
      {add.onAdd ? (
        (add.blockedReason || add.notice) && (
          <p className="mt-3 rounded-xl bg-muted px-3 py-2 text-xs text-muted-foreground">
            {add.blockedReason || add.notice}
          </p>
        )
      ) : (
        <p className="mt-3 rounded-xl bg-muted px-3 py-2 text-xs text-muted-foreground">
          Only the driver can add stops to this trip.
        </p>
      )}
      <div className="mt-4 max-h-[32rem] space-y-3 overflow-y-auto pr-1">
        {result.recommendations.map((rec) => (
          <div key={rec.id} className="flex gap-3 rounded-xl border border-border p-3.5">
            <span
              className={`flex size-9 shrink-0 items-center justify-center rounded-lg ${categoryStyles[rec.category].tone}`}
            >
              <Icon name={categoryStyles[rec.category].icon} className="size-4" />
            </span>
            <span className="min-w-0">
              <span className="block text-xs font-bold uppercase tracking-wide text-muted-foreground">
                Mile {Math.round(rec.mileMarker)} · {formatHoursIn(rec.hoursIn)}
              </span>
              <span className="mt-0.5 block text-sm font-extrabold text-foreground">
                {rec.name}
              </span>
              <span className="mt-0.5 block text-sm text-foreground">{rec.reason}</span>
              <span className="mt-1 block text-xs text-muted-foreground">
                {[
                  rec.rating
                    ? `★ ${rec.rating.toFixed(1)}${
                        rec.userRatingCount ? ` (${rec.userRatingCount.toLocaleString()})` : ""
                      }`
                    : "",
                  rec.detourMin >= 1 ? `${Math.round(rec.detourMin)} min detour` : "On the route",
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </span>
              {add.onAdd && (
                <AddButton
                  added={add.addedIds.includes(rec.id)}
                  blocked={Boolean(add.blockedReason)}
                  onAdd={() => add.onAdd?.(rec)}
                />
              )}
            </span>
          </div>
        ))}
      </div>
      <p className="mt-3 text-xs text-muted-foreground">
        Suggested by AI from Google Maps listings. Check hours before you go.
      </p>
      <Button variant="secondary" className="mt-3 w-full" onClick={onReset}>
        Change preferences
      </Button>
    </div>
  )
}

function AddButton({
  added,
  blocked,
  onAdd,
}: {
  added: boolean
  blocked: boolean
  onAdd: () => void
}) {
  if (added)
    return (
      <span className="mt-2 inline-flex items-center gap-1 text-xs font-bold text-emerald-600">
        <Icon name="check" className="size-3.5" />
        In your trip
      </span>
    )
  return (
    <Button
      variant="secondary"
      className="mt-2 min-h-8 px-3 py-1 text-xs"
      disabled={blocked}
      onClick={onAdd}
    >
      <Icon name="plus" className="size-3.5" />
      Add to trip
    </Button>
  )
}
