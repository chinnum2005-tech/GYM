import asyncio
import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from sqlalchemy import text

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.database import Base, engine
from app.core.events import event_broker

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    event_broker.set_loop(asyncio.get_running_loop())
    # Ensure schema exists in dev convenience mode; production uses Alembic migrations
    if settings.DATABASE_URL.startswith("sqlite"):
        import app.models  # noqa: F401
        Base.metadata.create_all(bind=engine)
    logger.info("%s API started (%s)", settings.APP_NAME, settings.ENVIRONMENT)
    yield
    logger.info("%s API shutting down", settings.APP_NAME)


_show_docs = settings.ENABLE_API_DOCS and not settings.is_production
app = FastAPI(
    title=f"{settings.APP_NAME} API",
    description="Single-Gym Membership Management System backend (Customer Portal + Admin Portal).",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs" if _show_docs else None,
    redoc_url="/redoc" if _show_docs else None,
    openapi_url="/openapi.json" if _show_docs else None,
)

class BodySizeLimitMiddleware:
    """Reject oversized bodies before they are parsed or spooled to disk.

    Counts the bytes actually received, so chunked requests without Content-Length
    are limited too.
    """

    def __init__(self, app, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        too_large = JSONResponse(status_code=413, content={"detail": "Request body is too large."})
        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > self.max_bytes:
            return await too_large(scope, receive, send)

        # Read up to the limit first, then replay the buffered messages to the app.
        buffered, total, more = [], 0, True
        while more:
            message = await receive()
            buffered.append(message)
            if message["type"] != "http.request":
                break
            total += len(message.get("body", b""))
            if total > self.max_bytes:
                return await too_large(scope, receive, send)
            more = message.get("more_body", False)

        async def replay():
            return buffered.pop(0) if buffered else await receive()

        await self.app(scope, replay, send)


app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.MAX_REQUEST_BODY_BYTES)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "X-Requested-With",
    ],
)


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    response.headers["X-Permitted-Cross-Domain-Policies"] = "none"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin-allow-popups"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "img-src 'self' data: blob: https://images.unsplash.com; "
        "connect-src 'self'; "
        "frame-src https://www.google.com; "
        "frame-ancestors 'none'; "
        "base-uri 'self'; "
        "form-action 'self'"
    )
    if settings.is_production:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, exc: Exception):
    logger.exception("Unhandled server error: %s", exc)
    return JSONResponse(
        status_code=500,
        content={"detail": "An unexpected internal error occurred."},
    )


@app.get("/health/live", tags=["Health"])
def liveness():
    """The process is up. Deliberately checks nothing else, so an outage elsewhere
    does not cause the host to restart a healthy instance."""
    return {"status": "ok"}


_storage_probe: dict = {"at": 0.0, "status": ""}


@app.get("/health/ready", tags=["Health"])
def readiness():
    """Whether this instance can serve traffic: database, Redis and file storage."""
    from app.core.rate_limit import is_strict_distributed, rate_limiter
    from app.core.uploads import storage_status

    database = "connected"
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:
        logger.error("Readiness database ping failed (%s)", type(exc).__name__)
        database = "unreachable"

    redis_ok, redis_status = rate_limiter.ping()
    redis_required = is_strict_distributed() or bool(get_settings().REDIS_URL.strip())

    # Public endpoint: reuse the storage answer briefly instead of calling it per request.
    if time.monotonic() - _storage_probe["at"] > 30 or not _storage_probe["status"]:
        _storage_probe.update(at=time.monotonic(), status=storage_status())
    storage = _storage_probe["status"]

    ready = database == "connected" and (redis_ok or not redis_required) and storage != "unreachable"
    return JSONResponse(
        status_code=200 if ready else 503,
        content={"status": "ok" if ready else "degraded", "database": database, "redis": redis_status, "storage": storage},
    )


@app.get("/health", tags=["Health"])
def health_check():
    from app.core.rate_limit import is_strict_distributed, rate_limiter

    db_ok = True
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        logger.exception("Health check database ping failed")
        db_ok = False

    redis_ok, redis_status = rate_limiter.ping()
    redis_required = is_strict_distributed() or bool(get_settings().REDIS_URL.strip())
    healthy = db_ok and (redis_ok if redis_required else True)

    if not healthy:
        return JSONResponse(
            status_code=503,
            content={
                "status": "degraded",
                "database": "connected" if db_ok else "unreachable",
                "redis": redis_status,
            },
        )
    return {
        "status": "ok",
        "database": "connected",
        "redis": redis_status,
        "app": settings.APP_NAME,
        "environment": settings.ENVIRONMENT,
    }


app.include_router(api_router, prefix=settings.API_V1_PREFIX)
