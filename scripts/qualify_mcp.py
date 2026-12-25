"""Run a sanitized acceptance check against an isolated HTTPS deployment."""

import argparse
import asyncio
from contextlib import asynccontextmanager
from importlib.metadata import version
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
from jsonschema import Draft202012Validator
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

REQUIRED_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}
HEADERS = {"Accept": "application/json, text/event-stream"}
PROFILE = {"diet": "veg", "city": "Bengaluru", "allergens": ["peanut"], "budget": 2500}


class QualificationError(RuntimeError):
    """A sanitized qualification failure."""


def require(condition, message: str) -> None:
    if not condition:
        raise QualificationError(message)


@asynccontextmanager
async def client(endpoint: str, token: str):
    async with (
        httpx.AsyncClient(
            headers={"Authorization": f"Bearer {token}"}, timeout=25, trust_env=False
        ) as http,
        streamable_http_client(endpoint, http_client=http) as (
            receive,
            send,
            session_id,
        ),
        ClientSession(receive, send) as mcp,
    ):
        initialized = await mcp.initialize()
        require(session_id() is None, "Unexpected transport session ID.")
        yield mcp, initialized.protocolVersion


async def call(mcp, schemas, name, arguments=None, *, error=None, outcome="success"):
    result = await mcp.call_tool(name, arguments)
    data = result.structuredContent
    require(
        data is not None and schemas[name].is_valid(data),
        f"{name} returned an invalid schema.",
    )
    if error:
        require(
            result.isError
            and data["outcome"] == "error"
            and data["error"]["code"] == error,
            f"{name} did not return the expected {error} rejection.",
        )
        return None
    require(
        not result.isError and data["outcome"] == outcome,
        f"{name} returned an unexpected outcome.",
    )
    return data["result"]


def check_server_logs(log_offsets: dict[Path, int], sensitive_values: tuple[str, ...]):
    for path, offset in log_offsets.items():
        try:
            with path.open("rb") as log:
                log.seek(offset)
                data = log.read()
        except OSError:
            raise QualificationError(
                "A supplied server log could not be read."
            ) from None
        require(
            bool(data.strip()), "A supplied server log has no entries from this run."
        )
        require(
            not any(value.encode() in data for value in sensitive_values),
            "A sensitive value appeared in the supplied server logs.",
        )


async def qualify(base: str, server_logs: list[Path]) -> None:
    started = monotonic()
    log_offsets = {
        path: path.stat().st_size if path.exists() else 0 for path in server_logs
    }
    endpoint = f"{base}/mcp"
    label = f"Qualification destination {uuid4().hex}"
    profile = PROFILE | {
        "address": {"label": label, "lat": 12.9680135, "lng": 77.587095}
    }
    async with httpx.AsyncClient(timeout=25, trust_env=False) as http:
        readiness = await http.get(f"{base}/health", timeout=90)
        require(
            readiness.status_code == 200 and readiness.json() == {"status": "ok"},
            "Database readiness check failed.",
        )
        rpc = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        rejected = await http.post(endpoint, json=rpc, headers=HEADERS)
        require(
            rejected.status_code == 401
            and rejected.headers.get("WWW-Authenticate") == "Bearer",
            "Exact /mcp path did not require bearer authentication.",
        )
        tokens = []
        for _ in range(2):
            issued = await http.post(f"{base}/api/eval/token", json=profile)
            require(issued.status_code == 200, "Evaluation token issuance failed.")
            tokens.append(issued.json()["token"])
        require(tokens[0] != tokens[1], "Evaluation token was reused.")
        primary, peer = tokens
        denied = await http.post(
            endpoint,
            json=rpc,
            headers=HEADERS
            | {
                "Authorization": f"Bearer {primary}",
                "Origin": "https://untrusted.invalid",
            },
        )
        require(denied.status_code == 403, "Unexpected browser origin was accepted.")

        async with (
            client(endpoint, primary) as (first, protocol),
            client(endpoint, peer) as (other, _),
        ):
            definitions = {tool.name: tool for tool in (await first.list_tools()).tools}
            require(REQUIRED_TOOLS <= definitions.keys(), "Missing required MCP tools.")
            schemas = {}
            for name in REQUIRED_TOOLS:
                definition = definitions[name]
                require(
                    definition.inputSchema.get("type") == "object"
                    and definition.outputSchema is not None
                    and definition.outputSchema.get("type") == "object",
                    f"{name} lacks typed input or output.",
                )
                Draft202012Validator.check_schema(definition.inputSchema)
                Draft202012Validator.check_schema(definition.outputSchema)
                schemas[name] = Draft202012Validator(definition.outputSchema)

            search = await call(
                first, schemas, "search_restaurants", {"query": "Mysore Masala Dosa"}
            )
            require(
                bool(search["restaurants"]),
                "Catalog search returned no matching results.",
            )
            menu = await call(first, schemas, "get_menu", {"restaurant_id": "R001"})
            require(
                "description" not in menu["restaurant"],
                "Catalog description was exposed.",
            )
            await call(
                first,
                schemas,
                "add_to_cart",
                {"dish_id": "D0010"},
                error="ALLERGEN_CONFLICT",
            )
            require(
                not (await call(first, schemas, "view_cart"))["items"],
                "Rejected add changed the cart.",
            )
            cart = await call(
                first, schemas, "add_to_cart", {"dish_id": "D0001", "quantity": 6}
            )
            require(cart["total"] == 2058, "Reference cart total differs from ₹2,058.")
            require(
                not (await call(other, schemas, "view_cart"))["items"],
                "Peer cart was not isolated.",
            )
            switched = await http.post(
                endpoint,
                json={
                    **rpc,
                    "method": "tools/call",
                    "params": {"name": "view_cart"},
                },
                headers=HEADERS
                | {
                    "Authorization": f"Bearer {peer}",
                    "Mcp-Session-Id": "qualification-probe",
                },
            )
            require(
                switched.status_code == 200
                and not switched.json()["result"]["structuredContent"]["result"][
                    "items"
                ],
                "Client-supplied session ID affected cart ownership.",
            )

            preview = await call(
                first, schemas, "preview_order", {"expected_version": cart["version"]}
            )
            confirmation = preview["confirmation_id"]
            require(
                preview["cart"]["total"] == 2058
                and preview["requires_second_approval"]
                and preview["destination_label"] == label,
                "Preview differed from the test approval.",
            )
            placement = {"confirmation_id": confirmation}
            await call(
                other, schemas, "place_order", placement, error="CONFIRMATION_NOT_FOUND"
            )
            pending = await call(
                first,
                schemas,
                "place_order",
                placement,
                outcome="second_approval_required",
            )
            challenge = pending["challenge_id"]
            require(
                pending["total"] == 2058
                and pending["expires_at"] == preview["expires_at"],
                "Second approval did not preserve the amount and expiry.",
            )
            require(
                await call(
                    first,
                    schemas,
                    "place_order",
                    placement,
                    outcome="second_approval_required",
                )
                == pending,
                "First-stage replay changed the second approval.",
            )
            placement["challenge_id"] = challenge
            receipt = await call(first, schemas, "place_order", placement)
            require(
                receipt["total"] == 2058 and receipt["status"] == "PLACED",
                "Unexpected placement receipt.",
            )
            require(
                await call(first, schemas, "place_order", placement) == receipt,
                "Placement replay changed the receipt.",
            )
            order = {"order_id": receipt["order_id"]}
            tracking = await call(first, schemas, "track_order", order)
            require(
                tracking["events"][0]["status"] == "PLACED",
                "No persisted placement event in tracking.",
            )
            await call(other, schemas, "track_order", order, error="ORDER_NOT_FOUND")
            await call(other, schemas, "cancel_order", order, error="ORDER_NOT_FOUND")
            await call(first, schemas, "cancel_order", order)
            require(
                (await call(first, schemas, "track_order", order))["status"]
                == "CANCELLED",
                "Cancellation was not persisted.",
            )

    check_server_logs(log_offsets, (*tokens, confirmation, challenge, label))
    print(
        f"PASS {base} | MCP {protocol} | SDK {version('mcp')} | {monotonic() - started:.1f}s"
    )
    print(
        "Eight required tools, bearer and origin checks, cart and order isolation, two approvals, replay, tracking and cancellation."
    )
    print(
        "Server log redaction: "
        + (
            "no generated secrets found in entries appended during the run."
            if server_logs
            else "not checked (no server logs supplied)."
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "base_url", help="Public HTTPS origin for the isolated deployment"
    )
    parser.add_argument(
        "--server-log",
        type=Path,
        action="append",
        default=[],
        help="Local log file receiving new server entries during the run",
    )
    args = parser.parse_args()
    url = urlsplit(args.base_url)
    if (
        url.scheme != "https"
        or not url.hostname
        or url.username is not None
        or url.path not in ("", "/")
        or url.query
        or url.fragment
    ):
        parser.error(
            "Supply an HTTPS origin without credentials, path, query or fragment."
        )
    try:
        asyncio.run(qualify(args.base_url.rstrip("/"), args.server_log))
    except QualificationError as error:
        parser.exit(1, f"FAIL {error}\n")
    except Exception as error:  # noqa: BLE001 (external responses can contain secrets)
        parser.exit(1, f"FAIL qualification interrupted ({type(error).__name__}).\n")


if __name__ == "__main__":
    main()
