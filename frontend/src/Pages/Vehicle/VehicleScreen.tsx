import { useState } from "react"
import { useNavigate } from "react-router"
import { useAppState } from "../../AppState"
import { Button, Card, Icon, SelectField, Title } from "../../components/ui"
import { WizardShell } from "../../components/Layout"
import { useVehicleLookup } from "../../hooks/useVehicleLookup"
import { specsSummary } from "../../lib/format"
import { TripSummary } from "./TripSummary"
import { ManualVehicleForm } from "./ManualVehicleForm"
import { VehicleLookupStatus } from "./VehicleLookupStatus"

const toOptions = (items: { value: string; label: string }[]) => items

export function VehicleScreen() {
  const { draft, updateVehicle } = useAppState()
  const navigate = useNavigate()
  const vehicle = draft.vehicle
  const [manual, setManual] = useState(vehicle.lookupState === "manual")
  const lookup = useVehicleLookup()
  const { years, makes, models, options } = lookup
  const listError = years.error || makes.error || models.error || options.error

  const change = (field: "year" | "make" | "model", value: string) => {
    const next = {
      ...vehicle,
      [field]: value,
      variantId: undefined,
      lookupState: "idle" as const,
      specs: null,
    }
    if (field === "year") {
      next.make = ""
      next.model = ""
    }
    if (field === "make") next.model = ""
    updateVehicle(next)
  }

  const changeVariant = (variantId: string) =>
    updateVehicle({ ...vehicle, variantId, lookupState: "idle", specs: null })

  const useCatalog = () => {
    setManual(false)
    updateVehicle({ year: "", make: "", model: "", variantId: undefined, lookupState: "idle", specs: null })
  }

  return (
    <WizardShell>
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_18rem]">
        <Card className="overflow-hidden">
          <div className="border-b border-border p-6 sm:p-8">
            <Title>Choose your vehicle</Title>
            <p className="mt-2 text-sm leading-6 text-muted-foreground">
              We’ll use your vehicle’s efficiency to make the cost estimate more
              useful.
            </p>
          </div>
          <div className="space-y-6 p-6 sm:p-8">
            {manual ? (
              <>
                <ManualVehicleForm
                  initial={vehicle.specs}
                  onSubmit={(specs) =>
                    updateVehicle({
                      year: "",
                      make: "",
                      model: "",
                      variantId: undefined,
                      lookupState: "manual",
                      specs,
                    })
                  }
                />
                {vehicle.lookupState === "manual" && vehicle.specs && (
                  <div className="rounded-2xl border border-emerald-100 bg-emerald-50 p-4 text-sm font-semibold text-emerald-700">
                    Using your specs: {specsSummary(vehicle.specs)}
                  </div>
                )}
                <button
                  type="button"
                  onClick={useCatalog}
                  className="text-sm font-semibold text-primary hover:underline"
                >
                  Pick from the vehicle list instead
                </button>
              </>
            ) : (
              <>
            <div className="grid gap-4 sm:grid-cols-3">
              <SelectField
                label="Year"
                value={vehicle.year}
                placeholder="Year"
                options={toOptions(years.items)}
                onChange={(event) => change("year", event.target.value)}
              />
              <SelectField
                label="Make"
                value={vehicle.make}
                placeholder="Make"
                disabled={!vehicle.year}
                options={toOptions(makes.items)}
                onChange={(event) => change("make", event.target.value)}
              />
              <SelectField
                label="Model"
                value={vehicle.model}
                placeholder="Model"
                disabled={!vehicle.make}
                options={toOptions(models.items)}
                onChange={(event) => change("model", event.target.value)}
              />
            </div>
            {options.items.length > 1 && (
              <SelectField
                label="Engine / transmission"
                value={vehicle.variantId ?? ""}
                placeholder="Choose your version"
                options={options.items.map((o) => ({ value: String(o.id), label: o.label }))}
                onChange={(event) => changeVariant(event.target.value)}
              />
            )}
            {listError && (
              <p className="text-sm text-rose-600">
                Couldn’t load the vehicle list. Check your connection, or enter specs
                manually.
              </p>
            )}
            <VehicleLookupStatus
              vehicle={vehicle}
              detail={lookup.detail}
              onConfirmTank={lookup.confirmTank}
              onEditTank={lookup.editTank}
              onRetry={lookup.retry}
              onManual={() => setManual(true)}
            />
                <button
                  type="button"
                  onClick={() => setManual(true)}
                  className="text-sm font-semibold text-primary hover:underline"
                >
                  Don’t see your vehicle? Enter specs manually
                </button>
              </>
            )}
          </div>
          <div className="flex flex-col-reverse gap-3 border-t border-border bg-slate-50/70 p-5 sm:flex-row sm:justify-between">
            <Button variant="ghost" onClick={() => navigate("/plans/new/trip")}>
              Back
            </Button>
            <Button
              disabled={!vehicle.specs || vehicle.lookupState === "searching"}
              onClick={() => navigate("/plans/new/results")}
            >
              Calculate trip <Icon name="arrow" className="size-4" />
            </Button>
          </div>
        </Card>
        <TripSummary
          origin={draft.trip.originLabel}
          destination={draft.trip.destinationLabel}
          passengers={draft.trip.passengers}
        />
      </div>
    </WizardShell>
  )
}
