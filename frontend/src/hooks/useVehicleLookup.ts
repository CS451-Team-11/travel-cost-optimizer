import { useCallback, useEffect, useRef, useState } from "react"
import { useAppState } from "../AppState"
import * as api from "../lib/api"
import { toSpecs } from "../lib/vehicleService"
import type { CatalogItem, CatalogOption, CatalogVehicle, FuelGrade } from "../types"

interface List<T> {
  items: T[]
  loading: boolean
  error: boolean
}

// Loads a dropdown list. Pass fetch=null while a parent choice is missing.
function useList<T>(key: string, fetch: (() => Promise<T[]>) | null): List<T> {
  const [state, setState] = useState<{ key: string; items: T[]; error: boolean }>({
    key: "",
    items: [],
    error: false,
  })
  const fetchRef = useRef(fetch)
  useEffect(() => {
    fetchRef.current = fetch
  })

  useEffect(() => {
    const load = fetchRef.current
    if (!load) return
    let cancelled = false
    load()
      .then((items) => !cancelled && setState({ key, items, error: false }))
      .catch(() => !cancelled && setState({ key, items: [], error: true }))
    return () => {
      cancelled = true
    }
  }, [key])

  // A list is only valid for the key it was loaded with.
  const current = fetch !== null && state.key === key
  return {
    items: current ? state.items : [],
    loading: fetch !== null && !current,
    error: current && state.error,
  }
}

// Drives the vehicle screen from the fueleconomy.gov catalog (via our API):
// year -> make -> model -> variant -> specs. Specs are committed to the draft
// only when complete. Gas and hybrid vehicles also need the driver to confirm a
// tank size, because the catalog doesn't have one.
export function useVehicleLookup() {
  const { draft, updateVehicle } = useAppState()
  const { year, make, model, variantId, specs } = draft.vehicle

  const years = useList<CatalogItem>("years", api.listVehicleYears)
  const makes = useList<CatalogItem>(
    `makes:${year}`,
    year ? () => api.listVehicleMakes(year) : null,
  )
  const models = useList<CatalogItem>(
    `models:${year}:${make}`,
    year && make ? () => api.listVehicleModels(year, make) : null,
  )
  const options = useList<CatalogOption>(
    `options:${year}:${make}:${model}`,
    year && make && model ? () => api.listVehicleOptions(year, make, model) : null,
  )

  // A model with a single variant needs no extra choice.
  const onlyOption = options.items.length === 1 ? options.items[0] : null
  useEffect(() => {
    if (onlyOption && !variantId)
      updateVehicle((current) => ({ ...current, variantId: String(onlyOption.id) }))
  }, [onlyOption, variantId, updateVehicle])

  const noVariants = Boolean(model) && !options.loading && !options.error && options.items.length === 0
  useEffect(() => {
    if (noVariants)
      updateVehicle((current) =>
        current.lookupState === "not_found" ? current : { ...current, lookupState: "not_found" },
      )
  }, [noVariants, updateVehicle])

  // Fetch the chosen variant's record.
  const [detail, setDetail] = useState<CatalogVehicle | null>(null)
  const [attempt, setAttempt] = useState(0)
  const specsRef = useRef(specs)
  useEffect(() => {
    specsRef.current = specs
  })

  useEffect(() => {
    if (!variantId) return
    let cancelled = false
    const hasSpecs = Boolean(specsRef.current)
    if (!hasSpecs)
      updateVehicle((current) => ({ ...current, lookupState: "searching" }))
    api
      .getCatalogVehicle(variantId)
      .then((record) => {
        if (cancelled) return
        setDetail(record)
        if (hasSpecs) return // restored from an earlier visit; keep the driver's values
        const ready = toSpecs(record) // EVs; gas/hybrid return null until a tank is confirmed
        const next = ready
          ? { lookupState: "found" as const, specs: ready }
          : record.supported && record.needsTankSize
            ? { lookupState: "needs_tank" as const, specs: null }
            : { lookupState: "not_found" as const, specs: null }
        updateVehicle((current) =>
          current.variantId === variantId ? { ...current, ...next } : current,
        )
      })
      .catch((error: unknown) => {
        if (cancelled) return
        const status = (error as { status?: number }).status
        updateVehicle((current) => ({
          ...current,
          lookupState: status === 404 ? "not_found" : "error",
        }))
      })
    return () => {
      cancelled = true
    }
  }, [variantId, attempt, updateVehicle])

  const confirmTank = useCallback(
    (tankGal: number, fuel?: FuelGrade) => {
      if (!detail) return
      const next = toSpecs(detail, tankGal, fuel)
      if (next)
        updateVehicle((current) => ({ ...current, lookupState: "found", specs: next }))
    },
    [detail, updateVehicle],
  )

  const editTank = useCallback(
    () => updateVehicle((current) => ({ ...current, lookupState: "needs_tank", specs: null })),
    [updateVehicle],
  )

  const retry = useCallback(() => setAttempt((n) => n + 1), [])

  return {
    years,
    makes,
    models,
    options,
    // The record is only shown while it matches the selected variant.
    detail: detail && String(detail.id) === variantId ? detail : null,
    confirmTank,
    editTank,
    retry,
  }
}
