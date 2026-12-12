from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app import api, web
from app.config import Settings
from app.db import make_sessionmaker
from app.ratelimit import LoginRateLimiter


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(title="ops-request-portal", version="0.1.0",
                  description="Change requests com RBAC, workflow de aprovação e auditoria imutável.")
    app.state.settings = settings
    app.state.SessionLocal = make_sessionmaker(settings.database_url)
    app.state.login_limiter = LoginRateLimiter(settings.login_max_attempts, settings.login_window_seconds)
    app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
    app.include_router(api.router)
    app.include_router(web.router)

    @app.get("/health", include_in_schema=False)
    def health():
        return {"status": "ok"}

    return app
