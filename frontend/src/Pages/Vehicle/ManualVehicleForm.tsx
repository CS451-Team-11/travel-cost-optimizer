import { useState } from "react"
import { Button, Icon, SelectField, TextField } from "../../components/ui"
import { FUEL_LABELS } from "../../lib/format"
import type { FuelGrade, VehicleSpecs, VehicleType } from "../../types"

const TYPE_OPTIONS = [
  { value: "gas", label: "Gas" },
  { value: "hybrid", label: "Hybrid" },
  { value: "ev", label: "Electric (EV)" },
]

const FUEL_OPTIONS = (Object.keys(FUEL_LABELS) as FuelGrade[]).map((value) => ({
  value,
  label: FUEL_LABELS[value],
}))

// Sanity ranges so a typo (e.g. 320 MPG) can't produce a nonsense estimate.
const LIMITS = {
  mpg: [3, 150],
  tankGal: [1, 100],
  rangeMi: [20, 800],
  batteryKwh: [10, 250],
} as const

type Field = keyof typeof LIMITS

const LABELS: Record<Field, string> = {
  mpg: "Fuel economy (MPG)",
  tankGal: "Fuel tank size (gallons)",
  rangeMi: "Full-charge range (miles)",
  batteryKwh: "Battery size (kWh)",
}

export function ManualVehicleForm({
  initial,
  onSubmit,
}: {
  initial: VehicleSpecs | null
  onSubmit: (specs: VehicleSpecs) => void
}) {
  const [type, setType] = useState<VehicleType>(initial?.type ?? "gas")
  const [fuel, setFuel] = useState<FuelGrade>(initial?.fuel ?? "regular")
  const [values, setValues] = useState<Record<Field, string>>({
    mpg: initial?.mpg?.toString() ?? "",
    tankGal: initial?.tankGal?.toString() ?? "",
    rangeMi: initial?.rangeMi?.toString() ?? "",
    batteryKwh: initial?.batteryKwh?.toString() ?? "",
  })
  const [errors, setErrors] = useState<Partial<Record<Field, string>>>({})

  const fields: Field[] = type === "ev" ? ["rangeMi", "batteryKwh"] : ["mpg", "tankGal"]

  const submit = () => {
    const nextErrors: Partial<Record<Field, string>> = {}
    const parsed: Partial<Record<Field, number>> = {}
    for (const field of fields) {
      const value = Number(values[field])
      const [min, max] = LIMITS[field]
      if (!values[field].trim() || !Number.isFinite(value))
        nextErrors[field] = "Enter a number."
      else if (value < min || value > max)
        nextErrors[field] = `Enter a value between ${min} and ${max}.`
      else parsed[field] = value
    }
    setErrors(nextErrors)
    if (Object.keys(nextErrors).length) return
    onSubmit(
      type === "ev"
        ? { type, rangeMi: parsed.rangeMi, batteryKwh: parsed.batteryKwh }
        : { type, fuel, mpg: parsed.mpg, tankGal: parsed.tankGal },
    )
  }

  return (
    <div className="space-y-4 rounded-2xl border border-border bg-slate-50/60 p-5">
      <p className="text-sm text-muted-foreground">
        Towing, hauling or driving an RV? Enter your own numbers for an accurate
        estimate (check your manual or recent fill-ups). Stops are only planned
        at stations that list a price for the fuel you choose.
      </p>
      <div className="grid gap-4 sm:grid-cols-3">
        <SelectField
          label="Vehicle type"
          placeholder="Type"
          value={type}
          options={TYPE_OPTIONS}
          onChange={(event) => {
            setType(event.target.value as VehicleType)
            setErrors({})
          }}
        />
        {type !== "ev" && (
          <SelectField
            label="Fuel"
            placeholder="Fuel"
            value={fuel}
            options={FUEL_OPTIONS}
            onChange={(event) => setFuel(event.target.value as FuelGrade)}
          />
        )}
        {fields.map((field) => (
          <TextField
            key={field}
            label={LABELS[field]}
            type="number"
            inputMode="decimal"
            min={LIMITS[field][0]}
            max={LIMITS[field][1]}
            step="any"
            value={values[field]}
            error={errors[field]}
            onChange={(event) => setValues({ ...values, [field]: event.target.value })}
          />
        ))}
      </div>
      <Button type="button" onClick={submit}>
        <Icon name="check" className="size-4" /> Use these specs
      </Button>
    </div>
  )
}
