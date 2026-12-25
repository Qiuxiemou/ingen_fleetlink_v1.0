import asyncio
import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exception_handlers import (
    http_exception_handler,
    request_validation_exception_handler,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response

from app.api.console import Feed
from app.api.console import router as console_router
from app.api.control import active_operators
from app.api.control import router as control_router
from app.api.missions import router as missions_router
from app.api.robots import ErrorDetail, ErrorResponse
from app.api.robots import router as robots_router
from app.core import metrics
from app.core.config import settings
from app.core.logging import correlation, setup_logging
from app.db.database import check_database
from app.gateway.link import router as link_router
from app.services import commands, missions
from app.services.ingestion import Writer

setup_logging()

logger = logging.getLogger("fleetlink")


async def expire_commands() -> None:
    next_assignment = 0.0
    while True:
        if commands.store.initialized is not None:
            try:
                await asyncio.to_thread(commands.store.sweep, active_operators)
            except SQLAlchemyError:
                logger.warning("Command storage unavailable during expiry sweep")
        if settings.fleet_store_enabled and missions.store.initialized is not None:
            try:
                if time.monotonic() >= next_assignment:
                    await asyncio.to_thread(
                        missions.store.auto_assign, "mission-worker"
                    )
                    next_assignment = time.monotonic() + 1
                await asyncio.to_thread(missions.store.tick)
            except SQLAlchemyError:
                logger.warning("Mission storage unavailable during scheduling")
        await asyncio.sleep(0.1)


async def observe_loop() -> None:
    while True:
        start = time.perf_counter()
        await asyncio.sleep(0.1)
        metrics.loop_delay.observe(max(0, time.perf_counter() - start - 0.1))


@asynccontextmanager
async def lifespan(application: FastAPI):
    application.state.feed = Feed()
    publisher = asyncio.create_task(application.state.feed.run())
    application.state.writer = Writer()
    writer = asyncio.create_task(application.state.writer.run())
    watch = asyncio.create_task(observe_loop())
    worker = asyncio.create_task(expire_commands())
    try:
        yield
    finally:
        writer.cancel()
        watch.cancel()
        worker.cancel()
        publisher.cancel()
        await asyncio.gather(writer, watch, worker, publisher, return_exceptions=True)


app = FastAPI(
    title="InGen FleetLink",
    description="Fleet connectivity and mission backend",
    version="0.1.0",
    lifespan=lifespan,
)
app.add_api_route("/metrics", metrics.scrape, include_in_schema=False)
app.include_router(robots_router)
app.include_router(link_router)
app.include_router(control_router)
app.include_router(missions_router)
app.include_router(console_router)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    try:
        request_id = str(uuid.UUID(request.headers.get("x-request-id", "")))
    except ValueError:
        request_id = str(uuid.uuid4())
    correlation.set(request_id)
    request.state.request_id = request_id
    start_time = time.perf_counter()

    try:
        response = await call_next(request)
    except Exception:
        logger.exception(
            "HTTP request failed",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": 500,
            },
        )
        if not request.url.path.startswith("/v1/"):
            raise
        response = versioned_error(
            request, 500, "INTERNAL_ERROR", "Internal server error"
        )

    duration_ms = round((time.perf_counter() - start_time) * 1000, 2)

    response.headers["X-Request-ID"] = request_id

    logger.info(
        "HTTP request completed in %s ms",
        duration_ms,
        extra={
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "status_code": response.status_code,
        },
    )

    return response


def versioned_error(
    request: Request, status: int, code: str, message: str
) -> JSONResponse:
    body = ErrorResponse(
        error=ErrorDetail(code=code, message=message),
        request_id=request.state.request_id,
    )
    return JSONResponse(status_code=status, content=body.model_dump())


@app.exception_handler(StarletteHTTPException)
async def handle_http_error(request: Request, exc: StarletteHTTPException) -> Response:
    if not request.url.path.startswith("/v1/"):
        return await http_exception_handler(request, exc)
    if isinstance(exc.detail, dict):
        code, message = exc.detail["code"], exc.detail["message"]
    else:
        code, message = f"HTTP_{exc.status_code}", str(exc.detail)
    response = versioned_error(request, exc.status_code, code, message)
    if exc.headers:
        response.headers.update(exc.headers)
    return response


@app.exception_handler(RequestValidationError)
async def handle_validation_error(
    request: Request, exc: RequestValidationError
) -> Response:
    if not request.url.path.startswith("/v1/"):
        return await request_validation_exception_handler(request, exc)
    return versioned_error(request, 422, "VALIDATION_ERROR", "Invalid request data")


@app.get("/")
def root() -> dict[str, str]:
    return {"message": "Welcome to InGen FleetLink"}


@app.get("/healthz")
def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/readyz")
def readiness_check() -> dict[str, str]:
    if not check_database():
        raise HTTPException(
            status_code=503,
            detail="Database unavailable",
        )

    return {"status": "ready"}
