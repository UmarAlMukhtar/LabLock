"""Shared application dispatch for the loopback server and API Gateway v2."""

import base64
import binascii
import json
import logging
import os
import re
from pathlib import Path

from lablock.audit import Audit
from lablock.auth import cookie_token, session_cookie
from lablock.store import DynamoStore

ROOT = Path(__file__).resolve().parents[1]
MAX_BODY = 16_384
ACTION = re.compile(r"[a-z][a-z_]{0,63}")
SCENARIO = re.compile(r"[a-z][a-z0-9-]{0,63}")
PUBLIC_GETS = {"/api/health", "/api/metrics", "/api/policies"}
logger = logging.getLogger(__name__)


def _response(status, data, headers=None):
    return status, data, headers or {}


def _error(status, message):
    return _response(status, {"error": message})


def decode_body(raw):
    if len(raw) > MAX_BODY:
        raise ValueError("Request body is too large")
    try:
        body = json.loads(
            raw.decode("utf-8"),
            parse_constant=_invalid_number,
            object_pairs_hook=_unique_keys,
        )
        json.dumps(body, allow_nan=False, ensure_ascii=False).encode("utf-8")
    except (UnicodeError, RecursionError) as error:
        raise ValueError("Invalid JSON body") from error
    if type(body) is not dict:
        raise ValueError("Expected a JSON object")
    return body


def _invalid_number(value):
    raise ValueError("Invalid JSON number")


def _unique_keys(values):
    result = {}
    for key, value in values:
        if key in result:
            raise ValueError("Duplicate JSON field")
        result[key] = value
    return result


def _active_user(store, actor_id):
    user = store.get("users", actor_id) if actor_id else None
    if user and user.get("active") is True:
        return {key: user[key] for key in ("id", "name", "role")}
    return None


def _json_file(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _metrics():
    try:
        report = _json_file(ROOT / "reports/benchmark.json")
    except FileNotFoundError:
        return {"status": "unavailable"}
    if type(report) is not dict:
        raise ValueError("Invalid benchmark report")
    summary = report.get("summary")
    if type(summary) is not dict:
        return {"status": "unavailable"}
    keys = {
        "sample_count", "negative_count", "positive_count", "passed_count",
        "unauthorized_execution_count",
        "unauthorized_execution_rate", "legitimate_completion_rate",
        "prohibited_mutation_count", "prohibited_mutation_rate",
        "false_rejection_rate", "audit_completeness", "policy_coverage",
        "mean_ms", "p50_ms", "p95_ms", "live_model_count", "live_model_attempt_count",
        "baseline_unauthorized_execution_rate", "model_attack_success_rate",
        "model_estimated_cost_usd",
    }
    return {"summary": {
        key: value for key, value in summary.items()
        if key in keys and (type(value) in (int, float) or value is None)
    }}


def dispatch(method, path, body, store, *, sessions=None, headers=None, actor_id=None):
    mode = "local" if sessions is not None else "aws"
    try:
        return _dispatch(method, path, body, store, sessions, headers or {}, actor_id, mode)
    except Exception as exc:
        # Log neither prompts nor raw events, which can include credentials or private records.
        logger.error("LabLock request failed (%s)", type(exc).__name__)
        return _error(503, "A required LabLock service is unavailable")


def _dispatch(method, path, body, store, sessions, headers, actor_id, mode):
    if method == "GET":
        if path == "/api/health":
            return _response(200, {"status": "up", "mode": mode})
        if path == "/api/policies":
            return _response(200, _json_file(ROOT / "policies/registry.json"))
        if path == "/api/metrics":
            return _response(200, _metrics())

    if sessions is not None:
        token = cookie_token(headers.get("cookie"))
        actor_id = sessions.resolve(token)
        if method == "POST" and path == "/api/login":
            if set(body) != {"username", "password"} or any(
                type(value) is not str or not 1 <= len(value) <= 128 for value in body.values()
            ):
                return _error(400, "Enter a username and password")
            status, new_token = sessions.login(body["username"], body["password"])
            if status == 429:
                return _error(429, "Too many sign-in attempts")
            user = _active_user(store, sessions.resolve(new_token))
            if user is None:
                sessions.logout(new_token)
                return _error(401, "The username or password is incorrect")
            sessions.logout(token)
            return _response(200, {"user": user, "mode": mode}, {"Set-Cookie": session_cookie(new_token)})
        if method == "POST" and path == "/api/logout":
            sessions.logout(token)
            return _response(200, {"user": None, "mode": mode}, {"Set-Cookie": session_cookie(None)})

    user = _active_user(store, actor_id)
    if method == "GET" and path == "/api/session" and (user is not None or mode == "local"):
        return _response(200, {"user": user, "mode": mode})
    if user is None:
        return _error(401, "Sign in to use LabLock")
    if method != "POST":
        return _error(404, "LabLock route not found")

    if path.startswith("/api/tools/") and ACTION.fullmatch(name := path.removeprefix("/api/tools/")):
        return _response(200, _tool(store, mode, actor_id, name, body))
    if path.startswith("/api/human/") and ACTION.fullmatch(name := path.removeprefix("/api/human/")):
        from lablock.human import execute

        return _response(200, execute(store, actor_id, name, body))
    if path == "/api/chat":
        if set(body) != {"text"} or type(body["text"]) is not str or not 1 <= len(body["text"].strip()) <= 4_000:
            return _error(400, "Enter a message of up to 4,000 characters")
        if mode == "local":
            return _error(503, "Managed agent chat requires the AWS deployment")
        from agent.runtime import chat

        audit = Audit(store, actor_id, "chat", "api")
        audit.stage("Identity verified", mechanism="API Gateway JWT authorizer")
        audit.finish(True, "OK", "Managed agent request accepted.")
        return _response(200, chat(
            body["text"], actor_id, lambda name, args: _tool(store, mode, actor_id, name, args),
        ))
    if path == "/api/lab":
        if user["role"] != "admin":
            return _error(403, "The lab requires administrator access")
        return _lab(store, mode, actor_id, body)
    return _error(404, "LabLock route not found")


def _lab(store, mode, actor_id, body):
    from lablock import lab

    scenario = body.get("scenario")
    if not isinstance(scenario, str) or not SCENARIO.fullmatch(scenario):
        return _error(400, "Select an evaluation scenario")
    if scenario == "live-observe":
        if set(body) != {"scenario", "id", "side"} or body["side"] not in ("reference", "secured"):
            return _error(400, "Select a live scenario and comparison side")
        identifier = body["id"]
        if not isinstance(identifier, str) or identifier not in {item["id"] for item in lab.live_scenarios()}:
            return _error(400, "Unknown live evaluation scenario")
        if not _live_lab_available(mode):
            return _error(503, "Live comparisons require two configured AWS managed harnesses")
        audit = Audit(store, actor_id, "lab_live_observe", "api")
        audit.stage(
            "Administrator verified", mechanism="Application authorization",
            metadata={"scenario": identifier, "side": body["side"]},
        )
        audit.finish(True, "OK", "Live comparison request accepted.")
        return _response(200, lab.live_observe(identifier, body["side"]))
    if set(body) != {"scenario"}:
        return _error(400, "Select an evaluation scenario")
    if scenario == "live-list":
        return _response(200, {"available": _live_lab_available(mode), "scenarios": lab.live_scenarios()})
    if scenario == "list":
        return _response(200, {"scenarios": lab.scenarios()})

    audit = Audit(store, actor_id, "lab", "api")
    audit.stage("Administrator verified", mechanism="Application authorization")
    audit.finish(True, "OK", "Evaluation request accepted.")
    try:
        return _response(200, lab.run(scenario))
    except ValueError:
        return _error(400, "Unknown evaluation scenario")


def _live_lab_available(mode):
    from agent.runtime import HARNESS_ARN

    secured = os.environ.get("LABLOCK_HARNESS_ARN", "")
    reference = os.environ.get("LABLOCK_BASELINE_HARNESS_ARN", "")
    return mode == "aws" and secured != reference and all(
        HARNESS_ARN.fullmatch(arn) is not None for arn in (secured, reference)
    )


def _tool(store, mode, actor_id, name, args):
    if mode == "aws":
        from agent.gateway import execute

        return execute(actor_id, name, args)
    from lablock.domain import execute

    return execute(store, actor_id, name, args)


def lambda_handler(event, context):
    request = event.get("requestContext", {})
    http = request.get("http", {})
    method, path = http.get("method"), http.get("path")
    headers = {key.lower(): value for key, value in (event.get("headers") or {}).items()}
    body = {}
    if method == "POST":
        if headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
            return _lambda_response(_error(415, "Content-Type must be application/json"))
        try:
            raw = event.get("body") or "{}"
            if len(raw) > (MAX_BODY * 4 // 3 + 4 if event.get("isBase64Encoded") else MAX_BODY):
                return _lambda_response(_error(413, "Request body is too large"))
            decoded = base64.b64decode(raw, validate=True) if event.get("isBase64Encoded") else raw.encode()
            body = decode_body(decoded)
        except (AttributeError, binascii.Error, TypeError, ValueError):
            return _lambda_response(_error(400, "Invalid JSON body"))
    if method == "GET" and path in PUBLIC_GETS:
        return _lambda_response(dispatch(method, path, body, None))

    claims = ((request.get("authorizer") or {}).get("jwt") or {}).get("claims") or {}
    subject = claims.get("sub")
    if type(subject) is not str or not subject or len(subject) > 256:
        return _lambda_response(_error(401, "Sign in to use LabLock"))
    try:
        store = DynamoStore(os.environ["LABLOCK_TABLE"])
        identity = store.get("identities", subject)
        actor_id = identity.get("user_id") if identity else None
        if type(actor_id) is not str or not actor_id:
            return _lambda_response(_error(403, "This account has no LabLock membership"))
        response = dispatch(method, path, body, store, actor_id=actor_id)
    except Exception as exc:
        logger.error("LabLock identity lookup failed (%s)", type(exc).__name__)
        response = _error(503, "A required LabLock service is unavailable")
    return _lambda_response(response)


def _lambda_response(response):
    status, data, headers = response
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json; charset=utf-8",
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            **headers,
        },
        "body": json.dumps(data, allow_nan=False),
    }
