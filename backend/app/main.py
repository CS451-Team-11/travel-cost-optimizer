from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings

# Fail fast with a clear message. Without a key, the Google clients created when
# the optimizer is imported fall back to Application Default Credentials and
# crash with a confusing error.
if not settings.maps_api_key:
    raise RuntimeError(
        "MAPS_API_KEY is not set. Copy backend/.env.example to backend/.env and "
        "set MAPS_API_KEY to your Google Maps Platform key "
        "(Routes API + Places API (New) enabled). See README: 'API keys'."
    )

from app.api import auth, health, optimize, recommend, trips, vehicles  # noqa: E402

app = FastAPI(title=settings.app_name)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router, prefix=settings.api_v1_prefix)
app.include_router(auth.router, prefix=settings.api_v1_prefix)
app.include_router(trips.router, prefix=settings.api_v1_prefix)
app.include_router(optimize.router, prefix=settings.api_v1_prefix)
app.include_router(recommend.router, prefix=settings.api_v1_prefix)
app.include_router(vehicles.router, prefix=settings.api_v1_prefix)


@app.get("/")
def root():
    return {"message": f"{settings.app_name} API"}
