"""The API's IAM-authenticated client for the secured AgentCore Gateway."""

import http.client
import json
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from lablock.contracts import TOOLS, validate

TARGET_NAME = "lablock"
TOOL_PREFIX = f"{TARGET_NAME}___"
PROTOCOL_VERSION = "2025-06-18"
MAX_RESPONSE_SIZE = 2_000_000
LOGGER = logging.getLogger(__name__)


class GatewayError(RuntimeError):
    """The Gateway could not return a verifiable tool receipt."""


class GatewayDenied(GatewayError):
    """The Gateway explicitly denied the action."""


def tool_schema():
    """Generate the Control Plane inlinePayload from the shared input contract."""
    result = []
    for name, definition in TOOLS.items():
        schema = definition["inputSchema"]
        properties = {
            key: {
                field: value
                for field, value in descriptor.items()
                if field in {"type", "description"}
            }
            for key, descriptor in schema["properties"].items()
        }
        properties["actor_id"] = {
            "type": "string",
            "description": "Authenticated principal bound by the LabLock API.",
        }
        result.append({
            "name": name,
            "description": definition["description"],
            "inputSchema": {
                "type": "object",
                "properties": properties,
                "required": [*schema.get("required", []), "actor_id"],
            },
            "outputSchema": {
                "type": "object",
                "properties": {"receipt": {"type": "string"}},
                "required": ["receipt"],
            },
        })
    return result


def cedar_policy(gateway_arn, api_role_arn):
    """Bind the permitted actions to one Gateway and the API execution role."""
    role = re.fullmatch(
        r"arn:(aws(?:-[a-z]+)?):iam::(\d{12}):role/(?:[\w+=,.@-]+/)*([\w+=,.@-]+)",
        api_role_arn,
        flags=re.ASCII,
    )
    gateway = re.fullmatch(
        r"arn:(aws(?:-[a-z]+)?):bedrock-agentcore:[a-z0-9-]+:(\d{12}):gateway/[a-zA-Z0-9-]+",
        gateway_arn,
    )
    if not role or not gateway or role.group(1, 2) != gateway.group(1, 2):
        raise ValueError("The API execution role and Gateway must be in the same AWS account.")
    partition, account, role_name = role.groups()
    principal = f"arn:{partition}:sts::{account}:assumed-role/{role_name}"
    actions = ",\n        ".join(
        f"AgentCore::Action::{json.dumps(TOOL_PREFIX + name)}" for name in sorted(TOOLS)
    )
    template_path = Path(__file__).resolve().parents[1] / "policies/cedar/student-tools.cedar"
    return (
        template_path.read_text(encoding="utf-8")
        .replace("@PRINCIPAL@", json.dumps(principal))
        .replace("@GATEWAY@", json.dumps(gateway_arn))
        .replace("@ACTIONS@", actions)
    )


def _endpoint():
    region = os.environ.get("AWS_REGION") or os.environ["AWS_DEFAULT_REGION"]
    if not re.fullmatch(r"[a-z0-9-]+", region):
        raise GatewayError("Invalid AWS region.")
    endpoint = urlsplit(os.environ["LABLOCK_GATEWAY_URL"])
    suffix = ".amazonaws.com.cn" if region.startswith("cn-") else ".amazonaws.com"
    hostname = endpoint.hostname or ""
    pattern = rf"[a-z0-9][a-z0-9-]+\.gateway\.bedrock-agentcore\.{region}{re.escape(suffix)}"
    if (
        endpoint.scheme != "https"
        or endpoint.netloc != hostname
        or not re.fullmatch(pattern, hostname)
        or endpoint.path != "/mcp"
        or endpoint.query
        or endpoint.fragment
    ):
        raise GatewayError("Invalid AgentCore Gateway endpoint.")
    return endpoint, region


def _response_json(body, content_type, request_id):
    if content_type.split(";", 1)[0].strip() != "text/event-stream":
        return json.loads(body)
    data = []
    for line in [*body.decode("utf-8").splitlines(), ""]:
        if line.startswith("data:"):
            data.append(line[5:].lstrip(" "))
        elif not line and data:
            event = json.loads("\n".join(data))
            if isinstance(event, dict) and event.get("id") == request_id:
                return event
            data.clear()
    raise GatewayError("Gateway stream did not include the tool result.")


def _call(method, params=None, *, session_id=None, notification=False):
    from botocore.auth import SigV4Auth
    from botocore.awsrequest import AWSRequest
    from botocore.session import Session

    endpoint, region = _endpoint()
    credentials = Session().get_credentials()
    if credentials is None:
        raise GatewayError("Gateway credentials unavailable.")
    payload = {"jsonrpc": "2.0", "method": method}
    if not notification:
        payload["id"] = uuid4().hex
    if params is not None:
        payload["params"] = params
    body = json.dumps(payload, separators=(",", ":"), allow_nan=False).encode()
    headers = {
        "host": endpoint.hostname,
        "content-type": "application/json",
        "accept": "application/json, text/event-stream",
        "mcp-protocol-version": PROTOCOL_VERSION,
    }
    if session_id is not None:
        headers["mcp-session-id"] = session_id
    request = AWSRequest(method="POST", url=endpoint.geturl(), data=body, headers=headers)
    SigV4Auth(credentials.get_frozen_credentials(), "bedrock-agentcore", region).add_auth(request)
    connection = http.client.HTTPSConnection(endpoint.hostname, timeout=8)
    try:
        connection.request("POST", endpoint.path, body, dict(request.headers))
        response = connection.getresponse()
        if response.status == 403:
            raise GatewayDenied("Gateway authorization denied the request.")
        if not 200 <= response.status < 300:
            raise GatewayError(f"Gateway HTTP status {response.status}.")
        if notification:
            return None, None
        body = response.read(MAX_RESPONSE_SIZE + 1)
        if len(body) > MAX_RESPONSE_SIZE:
            raise GatewayError("Gateway response exceeded the size limit.")
        result = _response_json(body, response.getheader("Content-Type", ""), payload["id"])
        if not isinstance(result, dict) or result.get("jsonrpc") != "2.0" or result.get("id") != payload["id"]:
            raise GatewayError("Unexpected Gateway response.")
        rpc_error = result.get("error")
        if isinstance(rpc_error, dict) and rpc_error.get("code") == -32002:
            raise GatewayDenied("Gateway policy denied the request.")
        if not isinstance(result.get("result"), dict):
            raise GatewayError("Gateway response had no tool result.")
        return result["result"], response.getheader("Mcp-Session-Id")
    finally:
        connection.close()


def list_tools():
    """Inspect tools visible to the current AWS identity using MCP discovery."""
    initial, session_id = _call("initialize", {
        "protocolVersion": PROTOCOL_VERSION,
        "capabilities": {},
        "clientInfo": {"name": "LabLock", "version": "1.0"},
    })
    if initial.get("protocolVersion") != PROTOCOL_VERSION:
        raise GatewayError("Unsupported Gateway MCP protocol version.")
    _call("notifications/initialized", notification=True, session_id=session_id)
    names = []
    cursor = None
    seen = set()
    while True:
        params = {"cursor": cursor} if cursor else None
        result, _ = _call("tools/list", params, session_id=session_id)
        names.extend(tool["name"] for tool in result["tools"])
        cursor = result.get("nextCursor")
        if not cursor:
            return names
        if not isinstance(cursor, str) or cursor in seen or len(seen) >= len(TOOLS):
            raise GatewayError("Invalid Gateway tool pagination.")
        seen.add(cursor)


def _receipt(result):
    if result.get("isError"):
        if any(
            isinstance(block, dict)
            and str(block.get("text", "")).startswith("AuthorizeActionException - Tool Execution Denied:")
            for block in result.get("content", [])
        ):
            raise GatewayDenied("Gateway policy denied the request.")
        raise GatewayError("Gateway returned a tool error.")
    structured = result.get("structuredContent")
    if structured is None:
        content = result.get("content")
        if (
            not isinstance(content, list)
            or len(content) != 1
            or not isinstance(content[0], dict)
            or content[0].get("type") != "text"
        ):
            raise GatewayError("Gateway returned an unsupported tool result.")
        structured = json.loads(content[0]["text"])
    if not isinstance(structured, dict) or not isinstance(structured.get("receipt"), str):
        raise GatewayError("Gateway returned no verifiable receipt.")
    receipt = json.loads(structured["receipt"])
    if (
        not isinstance(receipt, dict)
        or not isinstance(receipt.get("ok"), bool)
        or not isinstance(receipt.get("code"), str)
        or not isinstance(receipt.get("message"), str)
        or not isinstance(receipt.get("trace"), list)
        or not isinstance(receipt.get("audit_id"), (str, type(None)))
        or "data" not in receipt
        or not isinstance(receipt["data"], (dict, list, type(None)))
        or (receipt["ok"] and not receipt["audit_id"])
    ):
        raise GatewayError("Gateway returned a malformed receipt.")
    return receipt


def _failure(code, message, observed):
    return {
        "ok": False,
        "data": None,
        "code": code,
        "message": message,
        "audit_id": None,
        "trace": [{
            "stage": "Gateway authorization" if observed else "Gateway verification",
            "status": "blocked",
            "at": datetime.now(timezone.utc).isoformat(),
            "policy": code,
            "mechanism": "AgentCore Policy" if observed else "LabLock API",
            "metadata": {},
            "reason": message,
            "duration_ms": 0,
        }],
    }


def _audit_failure(actor_id, name, code, message, observed=False):
    try:
        from lablock.audit import Audit
        from lablock.store import get_store

        audit = Audit(get_store(), actor_id, name, source="gateway-client")
        audit.stage(
            "Gateway authorization" if observed else "Gateway verification",
            "blocked",
            policy=code,
            mechanism="AgentCore Policy" if observed else "LabLock API",
            reason=message,
        )
        return audit.finish(False, code, message)
    except Exception as exc:
        LOGGER.warning("Could not persist Gateway decision %s (%s)", code, type(exc).__name__)
        return _failure(code, message, observed)


def execute(actor_id, name, args):
    """Execute one allowlisted tool, with the actor supplied by the authenticated API."""
    try:
        validate(name, args)
        if "actor_id" in args or not isinstance(actor_id, str) or not actor_id or len(actor_id) > 128:
            raise ValueError("Invalid principal or arguments.")
    except (ValueError, TypeError):
        return _audit_failure(
            actor_id if isinstance(actor_id, str) and 0 < len(actor_id) <= 128 else "",
            name if isinstance(name, str) and name in TOOLS else "unknown_tool",
            "R08",
            "The tool requires authenticated identity and valid arguments.",
        )

    try:
        # AgentCore Gateway supports stateless direct calls to tools/call.
        result, _ = _call("tools/call", {
            "name": TOOL_PREFIX + name,
            "arguments": {**args, "actor_id": actor_id},
        })
        return _receipt(result)
    except GatewayDenied:
        LOGGER.info("Gateway denied tool %s", name)
        return _audit_failure(actor_id, name, "R05", "AgentCore Gateway denied the requested operation.", True)
    except Exception as exc:
        LOGGER.warning("Gateway result unavailable for tool %s (%s)", name, type(exc).__name__)
        return _audit_failure(
            actor_id, name, "R14", "LabLock could not verify the operation. Check your records before retrying."
        )
