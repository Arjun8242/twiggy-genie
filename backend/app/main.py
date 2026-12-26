from collections import OrderedDict
from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import datetime
from logging import getLogger
from typing import get_args

import anyio
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from starlette.routing import Route

from backend.app.catalog.vocabulary import Allergen
from backend.app.commerce.fulfillment import run_simulator
from backend.app.config import ROOT
from backend.app.db import make_engine
from backend.app.genie import groq_intent
from backend.app.genie import router as genie_router
from backend.app.identity.routes import IssuanceLimits, router
from backend.app.mcp_transport import McpEndpoint
from backend.app.web import router as web_router

logger = getLogger(__name__)
IDENTITY_FIELDS = {
    "username",
    "password",
    "city",
    "diet",
    "allergens",
    "budget",
    "address",
}
ADDRESS_FIELDS = {"label", "lat", "lng"}
VALIDATION_CODES = {
    "extra_forbidden": "unknown_field",
    "json_invalid": "invalid_json",
    "missing": "required",
}


def create_app(
    engine: Engine | None = None,
    *,
    clock: Callable[[], datetime] | None = None,
    simulator_interval: float = 1.0,
    genie_classifier=groq_intent,
) -> FastAPI:
    mcp = McpEndpoint()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        application.state.engine = engine if engine is not None else make_engine()
        try:
            application.state.issuance_limits = IssuanceLimits()
            application.state.clock = clock
            application.state.genie_classifier = genie_classifier
            application.state.genie_conversations = OrderedDict()
            mcp.configure()
            async with mcp.manager.run(), anyio.create_task_group() as group:
                application.state.chat_tasks = group
                group.start_soon(
                    run_simulator, application.state.engine, clock, simulator_interval
                )
                try:
                    yield
                finally:
                    group.cancel_scope.cancel()
        finally:
            if engine is None:
                application.state.engine.dispose()

    application = FastAPI(title="Twiggy Genie", version="0.1.0", lifespan=lifespan)
    application.include_router(router)
    application.include_router(genie_router)
    application.router.routes.append(Route("/mcp", endpoint=mcp))

    @application.exception_handler(RequestValidationError)
    async def invalid_request(
        _request: Request, error: RequestValidationError
    ) -> JSONResponse:
        errors = {}
        for issue in error.errors():
            location = issue["loc"]
            field = "body"
            if (
                len(location) > 1
                and location[0] == "body"
                and location[1] in IDENTITY_FIELDS
            ):
                field = location[1]
            if (
                field == "address"
                and len(location) > 2
                and location[2] in ADDRESS_FIELDS
            ):
                field = f"address.{location[2]}"
            code = VALIDATION_CODES.get(issue["type"], "invalid_value")
            entry = {"field": field, "code": code}
            if field == "allergens" and issue["type"] == "literal_error":
                entry["allowed_values"] = get_args(Allergen)
            errors[field, code] = entry
        return JSONResponse(
            {"detail": "Invalid request fields.", "errors": list(errors.values())},
            status_code=422,
        )

    @application.exception_handler(SQLAlchemyError)
    async def database_error(
        _request: Request, _error: SQLAlchemyError
    ) -> JSONResponse:
        # PostgreSQL diagnostics can include whole rows even with hidden parameters.
        logger.error("Identity database operation failed")
        return JSONResponse({"detail": "Database operation failed."}, status_code=500)

    @application.middleware("http")
    async def prevent_caching(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api/") or request.url.path == "/mcp":
            response.headers["Cache-Control"] = "no-store"
        return response

    @application.get("/health")
    def health(request: Request) -> JSONResponse:
        try:
            with request.app.state.engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except SQLAlchemyError:
            return JSONResponse({"status": "unavailable"}, status_code=503)
        return JSONResponse({"status": "ok"})

    application.include_router(web_router)
    application.mount("/assets", StaticFiles(directory=ROOT / "frontend", html=True))
    return application


app = create_app()
