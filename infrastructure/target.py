"""Private Lambda target behind the secured AgentCore Gateway."""

import json
import os

from agent.gateway import TOOL_PREFIX
from lablock.contracts import TOOLS
from lablock.domain import execute
from lablock.store import get_store


def lambda_handler(event, context):
    custom = getattr(getattr(context, "client_context", None), "custom", None)
    if not isinstance(custom, dict):
        raise PermissionError("Gateway context is required.")
    gateway_id = custom.get("bedrockAgentCoreGatewayId")
    expected_gateway = os.environ.get("LABLOCK_GATEWAY_ID")
    original_tool = custom.get("bedrockAgentCoreToolName", "")
    if (
        custom.get("bedrockAgentCoreMessageVersion") != "1.0"
        or not gateway_id
        or (expected_gateway and gateway_id != expected_gateway)
        or not isinstance(original_tool, str)
        or not original_tool.startswith(TOOL_PREFIX)
    ):
        raise PermissionError("Invalid Gateway context.")
    name = original_tool.removeprefix(TOOL_PREFIX)
    if name not in TOOLS or not isinstance(event, dict):
        raise PermissionError("Tool execution denied.")
    actor_id = event.get("actor_id")
    if not isinstance(actor_id, str) or not actor_id or len(actor_id) > 128:
        raise PermissionError("Authenticated actor is required.")
    args = {field: value for field, value in event.items() if field != "actor_id"}
    receipt = execute(get_store(), actor_id, name, args, source="gateway")
    return {"receipt": json.dumps(receipt, allow_nan=False, separators=(",", ":"))}
