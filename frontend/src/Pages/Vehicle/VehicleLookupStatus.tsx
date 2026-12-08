import { useState } from "react"
import { Button, Icon, SelectField, TextField } from "../../components/ui"
import { FUEL_LABELS, specsSummary } from "../../lib/format"
import { fuelChoices, validateTank } from "../../lib/vehicleService"
import type { CatalogVehicle, DraftVehicle, FuelGrade } from "../../types"

function TankSizeForm({
  detail,
  onConfirm,
}: {
  detail: CatalogVehicle
  onConfirm: (tankGal: number, fuel: FuelGrade) => void
}) {
  const [value, setValue] = useState(String(detail.suggestedTankGal ?? ""))
  const [fuel, setFuel] = useState<FuelGrade>(detail.fuel ?? "regular")
  const [error, setError] = useState<string | null>(null)
  const choices = fuelChoices(detail.fuel)

  const submit = () => {
    const message = validateTank(value)
    setError(message)
    if (!message) onConfirm(Number(value), fuel)
  }

  return (
    <div className="space-y-4 rounded-2xl border border-indigo-100 bg-indigo-50 p-5">
      <div>
        <div className="text-sm font-extrabold text-foreground">
          {detail.year} {detail.make} {detail.model} · {detail.mpg} MPG
        </div>
        <p className="mt-1 text-sm leading-6 text-muted-foreground">
          The government database doesn’t list fuel tank sizes. We filled in a
          typical size for this vehicle class; check your owner’s manual and
          adjust if needed.
        </p>
      </div>
      {choices.length > 1 && (
        <div>
          <SelectField
            label="Fuel grade"
            placeholder="Fuel grade"
            value={fuel}
            options={choices.map((value) => ({ value, label: FUEL_LABELS[value] }))}
            onChange={(event) => setFuel(event.target.value as FuelGrade)}
          />
          <p className="mt-1.5 text-xs text-muted-foreground">
            We only plan stops at stations that list a price for this grade.
            {detail.fuel === "premium" &&
              " The EPA lists premium for this vehicle; pick Regular only if your owner’s manual allows it."}
          </p>
        </div>
      )}
      <TextField
        label="Fuel tank size (gallons)"
        type="number"
        inputMode="decimal"
        min={1}
        max={100}
        step="any"
        value={value}
        error={error ?? undefined}
        onChange={(event) => setValue(event.target.value)}
      />
      <Button type="button" onClick={submit}>
        <Icon name="check" className="size-4" /> Use these specs
      </Button>
    </div>
  )
}

const warn = "rounded-2xl border border-amber-200 bg-amber-50 p-5"

export function VehicleLookupStatus({
  vehicle,
  detail,
  onConfirmTank,
  onEditTank,
  onRetry,
  onManual,
}: {
  vehicle: DraftVehicle
  detail: CatalogVehicle | null
  onConfirmTank: (tankGal: number, fuel: FuelGrade) => void
  onEditTank: () => void
  onRetry: () => void
  onManual: () => void
}) {
  const manualLink = (
    <Button
      type="button"
      variant="secondary"
      className="mt-3 border-amber-200 bg-white text-amber-900"
      onClick={onManual}
    >
      Enter specs manually
    </Button>
  )

  return (
    <div className="min-h-28" aria-live="polite">
      {vehicle.lookupState === "idle" && (
        <div className="flex min-h-28 items-center justify-center rounded-2xl border border-dashed border-border bg-slate-50 px-5 text-center text-sm text-muted-foreground">
          Select a year, make, and model to find efficiency details.
        </div>
      )}
      {vehicle.lookupState === "searching" && (
        <div className="flex min-h-28 items-center justify-center gap-3 rounded-2xl border border-indigo-100 bg-indigo-50 text-sm font-bold text-primary">
          <span className="spinner size-5 rounded-full border-2 border-indigo-200 border-t-primary" />{" "}
          Looking up your vehicle…
        </div>
      )}
      {vehicle.lookupState === "needs_tank" && detail && (
        <TankSizeForm key={detail.id} detail={detail} onConfirm={onConfirmTank} />
      )}
      {vehicle.lookupState === "found" && vehicle.specs && (
        <div className="space-y-3">
          <div className="flex min-h-28 items-center gap-4 rounded-2xl border border-emerald-100 bg-emerald-50 p-5">
            <span className="flex size-11 shrink-0 items-center justify-center rounded-xl bg-white text-emerald-600">
              <Icon name={vehicle.specs.type === "ev" ? "bolt" : "car"} />
            </span>
            <span>
              <span className="block text-sm font-extrabold text-foreground">
                {vehicle.year} {vehicle.make} {vehicle.model}
              </span>
              <span className="mt-1 block text-sm font-semibold text-emerald-700">
                {specsSummary(vehicle.specs)}
              </span>
              {vehicle.specs.type !== "ev" && (
                <button
                  type="button"
                  onClick={onEditTank}
                  className="mt-1 text-xs font-semibold text-primary hover:underline"
                >
                  Change tank size or fuel
                </button>
              )}
            </span>
          </div>
          {detail?.warnings.map((message) => (
            <p key={message} className="rounded-xl bg-amber-50 px-4 py-3 text-sm text-amber-900">
              {message}
            </p>
          ))}
          {detail?.batteryKwhDerived && (
            <p className="text-xs text-muted-foreground">
              Battery size is estimated from the EPA range and efficiency rating.
            </p>
          )}
        </div>
      )}
      {vehicle.lookupState === "not_found" && (
        <div className={warn}>
          <div className="text-sm font-extrabold text-amber-900">
            We can’t plan with this vehicle
          </div>
          <p className="mt-1 text-sm leading-6 text-amber-800">
            {detail && !detail.supported
              ? detail.warnings[0]
              : "We couldn’t find specs for this selection. Try another variant, or enter your own numbers."}
          </p>
          {manualLink}
        </div>
      )}
      {vehicle.lookupState === "error" && (
        <div className={warn}>
          <div className="text-sm font-extrabold text-amber-900">
            Couldn’t reach the vehicle database
          </div>
          <p className="mt-1 text-sm leading-6 text-amber-800">
            Try again, or enter your vehicle’s specs yourself.
          </p>
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              variant="secondary"
              className="mt-3 border-amber-200 bg-white text-amber-900"
              onClick={onRetry}
            >
              Try again
            </Button>
            {manualLink}
          </div>
        </div>
      )}
    </div>
  )
}
