import {
  createContext,
  ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react"
import * as api from "./lib/api"
import {
  DraftVehicle,
  RouteId,
  RouteOption,
  TripDetails,
  TripPlan,
} from "./types"

const makeEmptyDraft = (): TripPlan => ({
  version: 1,
  id: "",
  name: "",
  createdAt: new Date().toISOString(),
  draft: true,
  trip: {
    originId: "",
    originLabel: "",
    originLat: null,
    originLng: null,
    destinationId: "",
    destinationLabel: "",
    destinationLat: null,
    destinationLng: null,
    passengers: 1,
    waypoints: [],
    maxDetourMi: 8,
  },
  vehicle: { year: "", make: "", model: "", lookupState: "idle", specs: null },
  routes: [],
  selectedRouteId: "",
})

interface AppStateValue {
  username: string | null // display name of the signed-in user
  userId: number | null
  plans: TripPlan[]
  plansLoaded: boolean
  draft: TripPlan
  notice: string
  login: (email: string, password: string) => Promise<void>
  register: (email: string, password: string, name: string) => Promise<void>
  logout: () => void
  updateProfile: (input: {
    firstName: string
    lastName: string
    bio: string
  }) => Promise<api.Profile>
  joinTrip: (code: string) => Promise<TripPlan>
  replacePlan: (plan: TripPlan) => void
  startNewPlan: () => void
  updateTrip: (trip: TripDetails) => void
  updateVehicle: (
    vehicle: DraftVehicle | ((current: DraftVehicle) => DraftVehicle),
  ) => void
  selectRoute: (id: RouteId) => void
  setRoutes: (routes: RouteOption[], selectedRouteId: RouteId) => void
  savePlan: (routes: RouteOption[]) => Promise<TripPlan | null>
  // Owner only: store a saved plan's new trip/routes on the server.
  saveChanges: (plan: TripPlan) => Promise<TripPlan>
  clearNotice: () => void
}

const AppStateContext = createContext<AppStateValue | null>(null)

export function AppStateProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<api.ApiUser | null>(() => {
    const auth = api.loadAuth()
    return auth?.token && auth.user ? auth.user : null
  })
  const [plans, setPlans] = useState<TripPlan[]>([])
  const [plansLoaded, setPlansLoaded] = useState(false)
  const [draft, setDraft] = useState<TripPlan>(makeEmptyDraft)
  const [notice, setNotice] = useState("")

  const logout = useCallback(() => {
    api.clearAuth()
    setUser(null)
    setPlans([])
    setPlansLoaded(false)
  }, [])

  // An expired or revoked token signs the user out.
  useEffect(() => {
    api.setUnauthorizedHandler(logout)
  }, [logout])

  // Saved trips live on the server; load them whenever someone signs in.
  const userId = user?.id ?? null
  useEffect(() => {
    if (userId === null) return
    let cancelled = false
    api
      .listTrips()
      .then((trips) => !cancelled && setPlans(trips))
      .catch(() => {})
      .finally(() => !cancelled && setPlansLoaded(true))
    return () => {
      cancelled = true
    }
  }, [userId])

  // Stable identities: effects (e.g. the vehicle lookup) depend on these.
  const actions = useMemo(
    () => ({
      login: async (email: string, password: string) =>
        setUser(await api.login(email, password)),
      register: async (email: string, password: string, name: string) =>
        setUser(await api.register(email, password, name)),
      logout,
      updateProfile: async (input: {
        firstName: string
        lastName: string
        bio: string
      }) => {
        const profile = await api.updateProfile(input)
        setUser((current) =>
          current ? { ...current, name: profile.firstName } : current,
        )
        return profile
      },
      replacePlan: (plan: TripPlan) =>
        setPlans((current) =>
          current.some((p) => p.id === plan.id)
            ? current.map((p) => (p.id === plan.id ? plan : p))
            : [plan, ...current],
        ),
      startNewPlan: () => setDraft(makeEmptyDraft()),
      // Changing the trip or vehicle invalidates any calculated routes.
      updateTrip: (trip: TripDetails) =>
        setDraft((current) => ({ ...current, trip, routes: [] })),
      updateVehicle: (
        vehicle: DraftVehicle | ((current: DraftVehicle) => DraftVehicle),
      ) =>
        setDraft((current) => ({
          ...current,
          vehicle:
            typeof vehicle === "function" ? vehicle(current.vehicle) : vehicle,
          routes: [],
        })),
      selectRoute: (id: RouteId) =>
        setDraft((current) => ({ ...current, selectedRouteId: id })),
      setRoutes: (routes: RouteOption[], selectedRouteId: RouteId) =>
        setDraft((current) => ({ ...current, routes, selectedRouteId })),
      clearNotice: () => setNotice(""),
    }),
    [logout],
  )

  const state = useMemo<AppStateValue>(
    () => ({
      username: user?.name ?? null,
      userId,
      plans,
      plansLoaded,
      draft,
      notice,
      ...actions,
      joinTrip: async (code) => {
        const plan = await api.joinTrip(code)
        actions.replacePlan(plan)
        setNotice(`You joined “${plan.name}”.`)
        return plan
      },
      saveChanges: async (plan) => {
        const saved = await api.updateTrip(plan.id, plan)
        actions.replacePlan(saved)
        setNotice("Your trip was updated.")
        return saved
      },
      savePlan: async (routes) => {
        if (!routes.length) return null
        const from = draft.trip.originLabel.split(",")[0]
        const to = draft.trip.destinationLabel.split(",")[0]
        const selectedRouteId = routes.some((r) => r.id === draft.selectedRouteId)
          ? draft.selectedRouteId
          : routes[0].id
        const saved = await api.createTrip({
          ...draft,
          draft: false,
          name: `${from} to ${to}`,
          createdAt: new Date().toISOString(),
          routes,
          selectedRouteId,
        })
        actions.replacePlan(saved)
        setNotice("Your trip plan was saved.")
        return saved
      },
    }),
    [user, userId, plans, plansLoaded, draft, notice, actions],
  )
  return (
    <AppStateContext.Provider value={state}>
      {children}
    </AppStateContext.Provider>
  )
}

export function useAppState() {
  const val = useContext(AppStateContext)
  if (!val)
    throw new Error("useAppState must be used within AppStateProvider")
  return val
}
