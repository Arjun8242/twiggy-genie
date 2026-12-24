import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from logging import getLogger
from typing import Annotated

from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from pydantic import BaseModel, Field, TypeAdapter, ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import JSONResponse

from backend.app.commerce import service
from backend.app.commerce.schemas import (
    ALLERGEN_VALUES,
    AddInput,
    AllergenInputDetails,
    CartView,
    Failure,
    Input,
    MenuInput,
    MenuResult,
    Rejection,
    SearchInput,
    SearchResult,
    Success,
)
from backend.app.identity.service import resolve_bearer

logger = getLogger(__name__)
LOCAL_HOST = re.compile(r"(localhost|127\.0\.0\.1|\[::1\])(?::[0-9]+)?")


@dataclass(frozen=True)
class ToolSpec:
    description: str
    input: type[Input]
    output: type[BaseModel]
    call: Callable

    def definition(self, name: str) -> types.Tool:
        schema = TypeAdapter(
            Annotated[self.output | Rejection, Field(discriminator="outcome")]
        ).json_schema(mode="serialization")
        return types.Tool(
            name=name,
            description=self.description,
            inputSchema=self.input.model_json_schema(),
            outputSchema={"type": "object", **schema},
            annotations=types.ToolAnnotations(readOnlyHint=name != "add_to_cart"),
        )


TOOLS = {
    "search_restaurants": ToolSpec(
        "Find open restaurants with dishes matching the caller's city, cart and filters.",
        SearchInput,
        Success[SearchResult],
        service.search_restaurants,
    ),
    "get_menu": ToolSpec(
        "Read a restaurant's menu, matching dishes and delivery availability.",
        MenuInput,
        Success[MenuResult],
        service.get_menu,
    ),
    "add_to_cart": ToolSpec(
        "Add a catalog dish to the caller's cart after validating the full resulting cart.",
        AddInput,
        Success[CartView],
        service.add_to_cart,
    ),
    "view_cart": ToolSpec(
        "Read the caller's cart, current totals, restrictions and conflicts.",
        Input,
        Success[CartView],
        lambda session, user_id, _args: service.view_cart(session, user_id),
    ),
}


def _result(value: BaseModel) -> types.CallToolResult:
    return types.CallToolResult(
        isError=isinstance(value, Rejection),
        structuredContent=value.model_dump(mode="json"),
        content=[types.TextContent(type="text", text=value.model_dump_json())],
    )


def _lookup_owner(engine, authorization: str):
    with Session(engine) as session:
        token = resolve_bearer(session, authorization)
        return token.user_id if token else None


class McpEndpoint:
    """Stateless MCP requests bind to an authenticated owner independently."""

    def __init__(self) -> None:
        server = Server("twiggy-genie")
        self.manager = StreamableHTTPSessionManager(
            server, stateless=True, json_response=True
        )
        self.allowed_hosts: set[str] = set()

        @server.list_tools()
        async def list_tools() -> list[types.Tool]:
            return [spec.definition(name) for name, spec in TOOLS.items()]

        @server.call_tool(validate_input=False)
        async def call_tool(name: str, arguments: dict) -> types.CallToolResult:
            # Pydantic applies the published schema and stricter coercion rules.
            # Handle failures here so the SDK never echoes untrusted inputs.
            spec = TOOLS.get(name)
            if spec is None:
                return _result(
                    Rejection(
                        error=Failure(
                            code="TOOL_NOT_FOUND", message="Tool unavailable."
                        )
                    )
                )
            try:
                args = spec.input.model_validate(arguments)
            except ValidationError as error:
                unknown_allergen = any(
                    issue["type"] == "literal_error"
                    and issue["loc"][-2:-1] == ("excluded_allergens",)
                    for issue in error.errors(
                        include_input=False, include_context=False, include_url=False
                    )
                )
                if unknown_allergen:
                    failure = Failure(
                        code="INVALID_ARGUMENT",
                        message="Choose a supported excluded allergen.",
                        details=AllergenInputDetails(
                            allowed_values=list(ALLERGEN_VALUES)
                        ),
                    )
                else:
                    failure = Failure(
                        code="INVALID_ARGUMENT", message="Invalid tool arguments."
                    )
                return _result(Rejection(error=failure))
            try:
                request: Request = server.request_context.request

                def run_tool():
                    with Session(request.app.state.engine) as session:
                        return spec.call(session, request.state.twiggy_owner, args)

                result = await run_in_threadpool(run_tool)
                if not isinstance(result, (Success, Rejection)):
                    result = spec.output(result=result)
                return _result(result)
            except service.Rejected as error:
                failure = error.failure
            except SQLAlchemyError:
                logger.error("MCP database operation failed")
                failure = Failure(
                    code="UNAVAILABLE",
                    message="Commerce service unavailable.",
                    retryable=True,
                )
            except Exception:  # noqa: BLE001 (SDK fallback would expose the exception text)
                logger.error("MCP tool operation failed")
                failure = Failure(
                    code="UNAVAILABLE", message="Commerce service unavailable."
                )
            return _result(Rejection(error=failure))

    def configure(self) -> None:
        self.allowed_hosts = {
            host.strip().lower()
            for host in os.getenv("TWIGGY_MCP_ALLOWED_HOSTS", "").split(",")
            if host.strip()
        }

    async def __call__(self, scope, receive, send) -> None:
        headers = Headers(scope=scope)
        hosts = headers.getlist("host")
        host = hosts[0].lower() if len(hosts) == 1 else ""
        if "origin" in headers or not (
            LOCAL_HOST.fullmatch(host) or host in self.allowed_hosts
        ):
            response = JSONResponse(
                {"detail": "Host or origin is not allowed."}, status_code=403
            )
        elif (
            scope["method"] == "POST"
            and headers.get("content-type", "").split(";")[0].strip().lower()
            != "application/json"
        ):
            response = JSONResponse(
                {"detail": "Expected application/json."}, status_code=400
            )
        else:
            values = headers.getlist("authorization")
            try:
                owner_id = (
                    await run_in_threadpool(
                        _lookup_owner, scope["app"].state.engine, values[0]
                    )
                    if len(values) == 1
                    else None
                )
            except SQLAlchemyError:
                logger.error("MCP authentication database operation failed")
                response = JSONResponse(
                    {"detail": "Authentication unavailable."}, status_code=503
                )
            else:
                if owner_id is not None:
                    scope.setdefault("state", {})["twiggy_owner"] = owner_id
                    await self.manager.handle_request(scope, receive, send)
                    return
                response = JSONResponse(
                    {"detail": "Invalid or missing credentials."},
                    status_code=401,
                    headers={"WWW-Authenticate": "Bearer"},
                )
        await response(scope, receive, send)
