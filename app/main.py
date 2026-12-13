from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles

from app import api, web
from app.config import Settings
from app.db import make_sessionmaker
from app.ratelimit import LoginRateLimiter

# Cabeçalhos de defesa em profundidade aplicados a todas as respostas.
# ``frame-ancestors 'none'`` (e o equivalente legado ``X-Frame-Options``) impede que outro site
# carregue o portal num iframe invisível e induza cliques em "Aprovar" (clickjacking).
# Não há CSP completa de propósito: o Swagger UI em /docs carrega scripts de CDN.
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "frame-ancestors 'none'",
    "Referrer-Policy": "same-origin",
}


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

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        return response

    @app.get("/health", include_in_schema=False)
    def health():
        return {"status": "ok"}

    return app
