import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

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


app = FastAPI(
    title=f"{settings.APP_NAME} API",
    description="Single-Gym Membership Management System backend (Customer Portal + Admin Portal).",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, exc: Exception):
    logger.exception("Unhandled server error: %s", exc)
    return JSONResponse(
        status_code=500,
        content={"detail": "An unexpected internal error occurred."},
    )


@app.get("/health", tags=["Health"])
def health_check():
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "environment": settings.ENVIRONMENT,
        "razorpay_configured": settings.razorpay_enabled,
    }


app.include_router(api_router, prefix=settings.API_V1_PREFIX)
