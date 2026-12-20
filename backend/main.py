import asyncio
from contextlib import asynccontextmanager
import logging
import os

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from backend.auth import get_account, router as auth_router
from backend.collection import router as collection_router
from backend.config import Settings, get_settings
from backend.dashboard import router as dashboard_router
from backend.request_queue import run_publisher, sqs_client
from database.store import get_store, store_for
from route_planner.delivery import router as delivery_routes
from route_planner.observations import checkpoint_snapshot, run_air_publisher
from route_planner.planner import router as planner_routes

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        stop = asyncio.Event()
        tasks = []
        if settings.sqs_queue_url:
            tasks.append(asyncio.create_task(
                run_publisher(store_for(settings), sqs_client(settings), settings.sqs_queue_url, stop),
            ))
        air_mode = os.getenv("AIR_MODE")
        if air_mode in ("shared_demo", "shared_cpcb"):
            tasks.append(asyncio.create_task(
                run_air_publisher(store_for(settings), stop, cpcb=air_mode == "shared_cpcb"),
            ))
        try:
            yield
        finally:
            stop.set()
            await asyncio.gather(*tasks)

    app = FastAPI(title="Winter Hacks API", version="0.1.0", lifespan=lifespan)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_store] = lambda: store_for(settings)

    @app.middleware("http")
    async def protect_browser_requests(request: Request, call_next):
        if request.url.path.startswith("/backend/") and request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            if request.headers.get("origin") not in settings.origins:
                return JSONResponse({"error": "Request origin is not allowed."}, status_code=403)
        response = await call_next(request)
        if request.url.path.startswith("/backend/"):
            response.headers["Cache-Control"] = "no-store"
            response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    app.add_middleware(
        CORSMiddleware, allow_origins=list(settings.origins), allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["Content-Type"],
    )

    @app.exception_handler(HTTPException)
    async def http_error(_request: Request, error: HTTPException):
        return JSONResponse({"error": error.detail}, status_code=error.status_code, headers=error.headers)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, error: RequestValidationError):
        first = error.errors()[0]
        field = ".".join(str(part) for part in first["loc"] if part not in {"body", "query"})
        message = "Check the submitted value for " + field + "." if field else "Check the submitted request."
        return JSONResponse({"error": message}, status_code=422)

    async def database_error(_request: Request, error: Exception):
        logger.error("Database operation failed: %s", type(error).__name__)
        return JSONResponse({"error": "The database is unavailable. Try again later."}, status_code=503)

    app.add_exception_handler(BotoCoreError, database_error)
    app.add_exception_handler(ClientError, database_error)

    @app.get("/backend/health")
    def health():
        return {"ok": True}

    @app.get("/backend/aqi_checkpoints", dependencies=[Depends(get_account)])
    def aqi_checkpoints(store=Depends(get_store)):
        return checkpoint_snapshot(store)

    app.include_router(planner_routes, prefix="/backend", dependencies=[Depends(get_account)])
    app.include_router(delivery_routes, prefix="/backend")
    app.include_router(auth_router)
    app.include_router(dashboard_router)
    app.include_router(collection_router)
    return app


app = create_app()
