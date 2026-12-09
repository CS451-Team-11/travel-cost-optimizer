# Frontend

React 19 + Vite + Tailwind. Talks to the FastAPI backend (see the root README for setup and API keys).

## Run

```
cd frontend
cp .env.example .env   # set VITE_GOOGLE_MAPS_API_KEY (and VITE_API_BASE_URL if the API isn't on :8000)
npm install
npm run dev            # http://localhost:5173
```

## Scripts

| Command | What it does |
| --- | --- |
| `npm run dev` | Dev server with hot reload |
| `npm run build` | Production build into `dist/` |
| `npm test` | Vitest unit tests (`src/**/*.test.ts`) |
| `npm run lint` | Oxlint |

## Layout

- `src/Pages/` screens: Login, Dashboard, TripDetails (locations, stops, detour, travelers), Vehicle (catalog or manual entry), Results (map, routes, stops), CostSplit.
- `src/AppState.tsx` app-wide state: signed-in user, saved trips (loaded from the API) and the trip being planned.
- `src/lib/api.ts` auth, saved trips, join codes and cost-split calls; `src/lib/optimizeApi.ts` starts and polls the route optimization job.
- `src/hooks/useVehicleLookup.ts` + `src/lib/vehicleService.ts` drive the vehicle screen from the backend’s fueleconomy.gov catalog (`/api/v1/vehicles`); `src/lib/api.ts` has the calls.

The login token is kept in `localStorage`; saved trips live on the server.
