from typing import Annotated

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode


class Settings(BaseSettings):
    app_name: str = "Roadtrip Planner"
    api_v1_prefix: str = "/api/v1"
    # Allowed browser origins. Set CORS_ORIGINS to a JSON array or a plain
    # comma-separated list, e.g. https://app.example.com,http://localhost:5173
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173"]
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/roadtrip_planner"
    jwt_secret: str = "dev-only-change-me"  # set a long random JWT_SECRET in production
    access_token_minutes: int = 60 * 24 * 7
    maps_api_key: str = ""
    places_requests_per_minute: int = 400  # keep below the SearchNearby per-minute quota
    nrel_api_key: str = "DEMO_KEY"  # DEMO_KEY is heavily rate limited; request a real key
    nrel_base_url: str = "https://developer.nlr.gov/api/alt-fuel-stations/v1"
    # Optional: powers AI stop recommendations. Without it the rest of the app
    # works and /recommendations returns 503.
    anthropic_api_key: str = ""

    # fueleconomy.gov vehicle web services (free, no key). Menus and vehicle
    # records change rarely, so responses are cached in memory.
    fueleconomy_base_url: str = "https://www.fueleconomy.gov/ws/rest"
    fueleconomy_timeout_s: float = 8.0
    fueleconomy_menu_ttl_s: int = 24 * 60 * 60
    fueleconomy_vehicle_ttl_s: int = 7 * 24 * 60 * 60

    # EIA weekly retail fuel prices: a labelled fallback when stations publish no
    # price. Optional; free key at https://www.eia.gov/opendata/register.php
    eia_api_key: str = ""
    eia_base_url: str = "https://api.eia.gov/v2"
    eia_timeout_s: float = 10.0
    eia_cache_ttl_s: int = 6 * 60 * 60

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, v):
        if isinstance(v, str):
            v = v.strip()
            if v.startswith("["):
                import json

                return json.loads(v)
            return [o.strip().rstrip("/") for o in v.split(",") if o.strip()]
        return v

    class Config:
        env_file = ".env"


settings = Settings()
