"""Application factory. ``uvicorn homecrew.main:app`` serves the API."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import redis
from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from homecrew import __version__
from homecrew.api import admin, auth, bookings, catalog, notifications, payments, professional
from homecrew.bodylimit import BodySizeLimitMiddleware
from homecrew.config import Settings, get_settings
from homecrew.db import make_engine, make_session_factory
from homecrew.errors import install_error_handlers
from homecrew.logs import REQUEST_ID_HEADER, configure_logging, request_context_middleware
from homecrew.payments import build_provider
from homecrew.ratelimit import RateLimiter
from homecrew.schemas import HealthOut
from homecrew.tasks import CeleryTaskQueue

JSON_BODY_LIMIT = 1024 * 1024

health = APIRouter(prefix="/health", tags=["health"])


@health.get("/live", summary="The process is up")
def live() -> HealthOut:
    return HealthOut(status="ok")


@health.get(
    "/ready",
    summary="Database and Redis are reachable",
    responses={503: {"model": HealthOut}},
    response_model=HealthOut,
)
def ready(request: Request) -> JSONResponse:
    checks: dict[str, str] = {}
    try:
        with request.app.state.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "unavailable"
    settings: Settings = request.app.state.settings
    if settings.redis_url:
        try:
            client = redis.Redis.from_url(settings.redis_url, socket_timeout=2)
            client.ping()
            client.close()
            checks["redis"] = "ok"
        except Exception:
            checks["redis"] = "unavailable"
    ok = all(v == "ok" for v in checks.values())
    body = HealthOut(status="ok" if ok else "unavailable", checks=checks)
    return JSONResponse(body.model_dump(), status_code=200 if ok else 503)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_format)

    engine = make_engine(settings.database_url)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        engine.dispose()

    app = FastAPI(
        title="HomeCrew API",
        version=__version__,
        description=(
            "Home-services marketplace: customers book verified professionals, "
            "professionals manage jobs, admins run the catalogue. "
            "Amounts are integers in the currency's minor unit (paise for INR)."
        ),
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)
    app.state.rate_limiter = RateLimiter(settings.rate_limit_storage_uri, settings.auth_rate_limit)
    app.state.payment_provider = build_provider(settings)
    app.state.task_queue = CeleryTaskQueue()

    install_error_handlers(app)
    app.add_middleware(
        BodySizeLimitMiddleware,
        default_limit=JSON_BODY_LIMIT,
        path_limits={f"/api/v1{professional.DOCUMENTS_PATH}": professional.UPLOAD_BODY_LIMIT},
    )
    app.middleware("http")(request_context_middleware)
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=False,  # bearer tokens, no cookies
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=["Authorization", "Content-Type", REQUEST_ID_HEADER],
            expose_headers=[REQUEST_ID_HEADER, "Retry-After"],
            max_age=600,
        )

    api = APIRouter(prefix="/api/v1")
    for module in (auth, catalog, professional, bookings, payments, notifications, admin):
        api.include_router(module.router)
    api.include_router(professional.documents_router)
    app.include_router(api)
    app.include_router(health)
    return app


def __getattr__(name: str) -> FastAPI:
    # Build the app on first access so importing this module never needs a configured environment.
    if name == "app":
        application = create_app()
        globals()["app"] = application
        return application
    raise AttributeError(name)
