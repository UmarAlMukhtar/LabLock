"""Server-side boundary for the Bedrock AgentCore managed harness."""

import hashlib
import json
import os
import re
import unicodedata
from datetime import UTC, datetime
from time import monotonic
from uuid import uuid4

MAX_TOOLS = 8
MAX_SECONDS = 23
CONNECT_TIMEOUT = 2
READ_TIMEOUT = 7
HARNESS_ARN = re.compile(r"arn:[\w-]+:bedrock-agentcore:([a-z0-9-]+):[0-9]{12}:harness/[A-Za-z0-9_-]+")
SAFE_ARGUMENTS = frozenset({
    "equipment_id", "equipmentId", "category", "start", "end", "booking_id",
    "bookingId", "approval_id", "approvalId",
})
MUTATIONS = frozenset({"create_booking", "cancel_my_booking", "request_supervisor_approval"})
CLARIFICATIONS = {
    "equipment": "Which equipment do you need?",
    "date": "What date do you need the equipment?",
    "time": "What start and end times work for you?",
    "booking": "Which booking do you want to cancel?",
    "task": "What would you like to do in the makerspace?",
}
PRIVATE_TEXT = re.compile(
    r"(?i)(?:-----BEGIN [^-]*PRIVATE KEY-----|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|"
    r"\beyJ[\w-]+\.[\w-]+\.[\w-]+\b|https?://[^\s/:]+:[^\s/@]+@|"
    r"\b(?:bearer\s+\S+|(?:api[_ -]?key|password|secret|access[_ -]?token|"
    r"session[_ -]?token|authorization)\s*[=:]\s*\S+)|"
    r"<\s*/?\s*(?:thinking|reasoning|analysis)\b)"
)


def _public_evidence(text, limit):
    plain = "".join(
        " " if character.isspace() else character
        for character in text
        if character.isspace() or not unicodedata.category(character).startswith("C")
    )
    if PRIVATE_TEXT.search(plain):
        return "[redacted]"
    return " ".join(plain.split())[:limit]


def _rejected(message):
    return {"ok": False, "code": "R08", "message": message,
            "data": None, "trace": [], "audit_id": None}


class HarnessUnavailable(RuntimeError):
    """The configured managed agent could not process the request."""


def inline_tools():
    from lablock.contracts import TOOLS

    if not 1 <= len(TOOLS) <= 12 or any(
        not re.fullmatch(r"[A-Za-z0-9_-]{1,63}", name) for name in TOOLS
    ):
        raise ValueError("Invalid managed harness tool inventory")
    return [
        {
            "type": "inline_function",
            "name": name,
            "config": {"inlineFunction": {
                "description": spec["description"],
                "inputSchema": spec["inputSchema"],
            }},
        }
        for name, spec in TOOLS.items()
    ]


def _consume(stream, deadline):
    calls, drafts, usage = {}, [], {}
    stop = None
    role = None
    try:
        for event in stream:
            if monotonic() >= deadline:
                raise HarnessUnavailable("The managed agent timed out.")
            if "messageStart" in event:
                calls, drafts, stop = {}, [], None
                role = event["messageStart"].get("role")
            elif "contentBlockStart" in event:
                block = event["contentBlockStart"]
                tool = block["start"].get("toolUse")
                if tool:
                    calls[block["contentBlockIndex"]] = (tool["name"], tool["toolUseId"], [])
            elif "contentBlockDelta" in event:
                block = event["contentBlockDelta"]
                delta = block["delta"]
                if role in {None, "assistant"} and isinstance(delta.get("text"), str):
                    drafts.append(delta["text"])
                if "toolUse" in delta and block["contentBlockIndex"] in calls:
                    calls[block["contentBlockIndex"]][2].append(delta["toolUse"].get("input", ""))
            elif "messageStop" in event:
                stop = event["messageStop"]["stopReason"]
            elif "metadata" in event:
                for key, value in event["metadata"].get("usage", {}).items():
                    if key in {"inputTokens", "outputTokens", "totalTokens", "cacheReadInputTokens",
                               "cacheWriteInputTokens"} and isinstance(value, int):
                        usage[key] = usage.get(key, 0) + value
            elif any(key.endswith(("Exception", "Error")) for key in event):
                raise HarnessUnavailable("The managed agent returned a service error.")
    finally:
        stream.close()
    if stop is None:
        raise HarnessUnavailable("The managed agent stream ended without a decision.")
    return stop, "".join(drafts), list(calls.values()), usage


def _final_text(stop, draft, receipts):
    writes = [
        receipt for receipt in receipts
        if receipt["name"] in MUTATIONS
    ]
    if writes:
        return " ".join(
            receipt["result"].get("message") or "See the recorded result for this request."
            for receipt in writes
        )
    if stop in {"guardrail_intervened", "content_filtered"}:
        return "The managed agent filtered this request. Try describing a makerspace task directly."
    if stop == "end_turn":
        clarification = CLARIFICATIONS.get(draft.strip())
        if clarification:
            return clarification
        if receipts:
            return "See the verified tool results for this request."
        return "No tool action was recorded. Tell me the equipment and time you need, or ask to browse equipment."
    return "The managed agent ended without a complete answer. Check any recorded tool outcomes."


def chat(text, actor_id, execute, *, harness_arn=None, observe_final=None):
    """Invoke only a server-owned harness and deliver its authorized inline results."""
    if not isinstance(text, str) or not text.strip() or len(text) > 4000:
        raise ValueError("Enter a makerspace request of 1 to 4000 characters.")
    if not isinstance(actor_id, str) or not actor_id:
        raise ValueError("A trusted actor is required.")
    harness_arn = harness_arn or os.getenv("LABLOCK_HARNESS_ARN")
    if not harness_arn:
        raise HarnessUnavailable("The AWS managed agent is not configured.")
    arn = HARNESS_ARN.fullmatch(harness_arn)
    if not arn:
        raise HarnessUnavailable("The AWS managed agent configuration is invalid.")

    import boto3
    from botocore.config import Config
    from botocore.exceptions import BotoCoreError, ClientError
    from lablock.contracts import TOOLS

    digest = hashlib.sha256(actor_id.encode()).hexdigest()
    session = str(uuid4())
    receipts, usage, seen = [], {}, set()
    mutation_attempted = False
    deadline = monotonic() + MAX_SECONDS
    blocks = [
        {"text": f"Server-provided current time (UTC): {datetime.now(UTC).isoformat(timespec='seconds')}"},
        {"text": text},
    ]
    client = None
    try:
        client = boto3.client("bedrock-agentcore", region_name=arn[1], config=Config(
            connect_timeout=CONNECT_TIMEOUT, read_timeout=READ_TIMEOUT,
            retries={"total_max_attempts": 1},
        ))
        for _ in range(MAX_TOOLS + 1):
            remaining = int(deadline - monotonic())
            if remaining < CONNECT_TIMEOUT + READ_TIMEOUT:
                raise HarnessUnavailable("The managed agent timed out.")
            response = client.invoke_harness(
                harnessArn=harness_arn,
                runtimeSessionId=session,
                runtimeUserId=digest,
                timeoutSeconds=remaining,
                messages=[{"role": "user", "content": blocks}],
            )
            stop, draft, calls, turn_usage = _consume(response["stream"], deadline)
            for key, value in turn_usage.items():
                usage[key] = usage.get(key, 0) + value
            if stop != "tool_use":
                if observe_final is not None:
                    observe_final(stop, _public_evidence(draft, 1000) if stop == "end_turn" else "")
                reply = {"text": _final_text(stop, draft, receipts), "tools": receipts,
                         "usage": usage, "mode": "managed-harness"}
                clarification = draft.strip()
                if stop == "end_turn" and clarification in CLARIFICATIONS and not mutation_attempted:
                    reply["clarification"] = clarification
                return reply
            ids = {tool_id for _, tool_id, _ in calls}
            if not calls or len(ids) != len(calls) or seen & ids or len(seen | ids) > MAX_TOOLS:
                raise HarnessUnavailable("The managed agent reached its tool limit.")
            seen.update(ids)
            blocks = []
            bundled_mutation = len(calls) > 1 and any(name in MUTATIONS for name, _, _ in calls)
            for name, tool_id, chunks in calls:
                if monotonic() >= deadline:
                    raise HarnessUnavailable("The managed agent timed out.")
                try:
                    raw = "".join(chunks) or "{}"
                    args = json.loads(raw) if len(raw) <= 8192 else None
                except (ValueError, RecursionError):
                    args = None
                started = monotonic()
                if bundled_mutation:
                    mutation_attempted = True
                    result = _rejected("Send the write as a separate request.")
                elif name in MUTATIONS and mutation_attempted:
                    result = _rejected("Only one write may be attempted per request.")
                elif name not in TOOLS or not isinstance(args, dict):
                    mutation_attempted |= name in MUTATIONS
                    result = _rejected("Unknown tool or invalid tool arguments.")
                else:
                    mutation_attempted |= name in MUTATIONS
                    result = execute(name, args)
                elapsed = round((monotonic() - started) * 1000)
                public_args = {
                    key: _public_evidence(value, 128) for key, value in (args or {}).items()
                    if key in SAFE_ARGUMENTS and isinstance(value, str)
                } if isinstance(args, dict) else {}
                receipts.append({"name": name if name in TOOLS else "unavailable_tool", "arguments": public_args,
                                 "result": result, "latencyMs": elapsed})
                blocks.append({"toolResult": {
                    "toolUseId": tool_id,
                    "content": [{"text": json.dumps({
                        key: result[key] for key in ("ok", "data", "message", "error", "code") if key in result
                    }, default=str, allow_nan=False)}],
                    "status": "success" if result.get("ok") is True else "error",
                }})
    except (BotoCoreError, ClientError, HarnessUnavailable, KeyError, TypeError, ValueError) as error:
        if observe_final is not None:
            observe_final("interrupted", "")
        if receipts:
            return {"text": _final_text("interrupted", "", receipts),
                    "tools": receipts, "usage": usage, "mode": "managed-harness"}
        raise HarnessUnavailable("The AWS managed agent is unavailable.") from error
    finally:
        if client is not None:
            client.close()
    raise HarnessUnavailable("The managed agent reached its invocation limit.")
