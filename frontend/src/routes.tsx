import { createBrowserRouter, Navigate, Outlet, useLocation } from "react-router"
import { useAppState } from "./AppState"
import { LoginScreen } from "./Pages/Login"
import { DashboardScreen } from "./Pages/Dashboard"
import { TripDetailsScreen } from "./Pages/TripDetails"
import { VehicleScreen } from "./Pages/Vehicle/VehicleScreen"
import { ResultsScreen } from "./Pages/Results/ResultsScreen"
import { CostSplitScreen } from "./Pages/CostSplit"
import { ProfileScreen } from "./Pages/Profile"
import { SettingsScreen } from "./Pages/Settings"
import { NotFoundScreen } from "./Pages/NotFound"

function HomeRedirect() {
  const { username } = useAppState()
  return <Navigate to={username ? "/dashboard" : "/login"} replace />
}

function AuthGuard() {
  const { username } = useAppState()
  const location = useLocation()
  return username ? (
    <Outlet />
  ) : (
    <Navigate to="/login" replace state={{ from: location.pathname }} />
  )
}

function VehicleGuard() {
  const { draft } = useAppState()
  const { originId, destinationId } = draft.trip
  return originId && destinationId && originId !== destinationId ? (
    <VehicleScreen />
  ) : (
    <Navigate to="/plans/new/trip" replace />
  )
}

function DraftResultsGuard() {
  const { draft } = useAppState()
  const { originId, destinationId } = draft.trip
  if (!originId || !destinationId || originId === destinationId)
    return <Navigate to="/plans/new/trip" replace />
  if (!draft.vehicle.specs) return <Navigate to="/plans/new/vehicle" replace />
  return <ResultsScreen />
}

export const router = createBrowserRouter([
  { path: "/", Component: HomeRedirect },
  { path: "/login", Component: LoginScreen },
  {
    Component: AuthGuard,
    children: [
      { path: "/dashboard", Component: DashboardScreen },
      { path: "/profile", Component: ProfileScreen },
      { path: "/settings", Component: SettingsScreen },
      { path: "/plans/new/trip", Component: TripDetailsScreen },
      { path: "/plans/new/vehicle", Component: VehicleGuard },
      { path: "/plans/new/results", Component: DraftResultsGuard },
      { path: "/plans/:planId/split", Component: CostSplitScreen },
      { path: "/plans/:planId", Component: ResultsScreen },
      { path: "*", Component: NotFoundScreen },
    ],
  },
])
