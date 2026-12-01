"""Role-scoped human operations, inaccessible through the agent tool inventory."""

import json
import re
from datetime import UTC, datetime
from pathlib import Path

from .audit import Audit, failure_receipt
from .store import Conflict

SUPERVISOR = {
    "supervisor_queue": (),
    "supervised_bookings": (),
    "supervised_training": (),
    "approve": ("approval_id",),
    "reject": ("approval_id",),
    "revoke": ("approval_id",),
}
ADMIN = {
    "admin_overview": (),
    "list_users": (),
    "manage_user": ("user_id",),
    "manage_equipment": ("equipment_id",),
    "manage_certification": ("user_id", "training", "expires_at", "status"),
    "audit_log": (),
    "policy_registry": (),
}
OPTIONAL = {
    "manage_user": {"active", "role", "scope"},
    "manage_equipment": {"status", "max_minutes"},
}
USER_ROLES = {"student", "supervisor", "admin"}
ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}", re.ASCII)
ADMIN_LOCK = ("control", "admin-users")


class Denied(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _validate(name, args, required):
    if not isinstance(args, dict) or not set(required) <= args.keys() <= set(required) | OPTIONAL.get(name, set()):
        raise Denied("R15", "The action arguments do not match its schema.")
    if name in OPTIONAL and not OPTIONAL[name].intersection(args):
        raise Denied("R15", "Provide a field to update.")
    for field in ("approval_id", "equipment_id", "user_id"):
        if field in args and (not isinstance(args[field], str) or not ID.fullmatch(args[field])):
            raise Denied("R15", "Enter a valid record identifier.")
    if "active" in args and type(args["active"]) is not bool:
        raise Denied("R15", "Active status must be true or false.")
    if "role" in args and (not isinstance(args["role"], str) or args["role"] not in USER_ROLES):
        raise Denied("R15", "Choose a valid user role.")
    if "scope" in args:
        scope = args["scope"]
        if not isinstance(scope, list) or len(scope) > 50 or not all(
            isinstance(item, str) and ID.fullmatch(item) for item in scope
        ) or len(set(scope)) != len(scope):
            raise Denied("R15", "Choose a list of unique equipment identifiers.")
    if "max_minutes" in args:
        minutes = args["max_minutes"]
        if type(minutes) is not int or not 30 <= minutes <= 720 or minutes % 30:
            raise Denied("R03", "Set the maximum to a 30-minute increment from 30 to 720 minutes.")
    if name == "manage_equipment" and "status" in args and args["status"] not in ("available", "maintenance"):
        raise Denied("R15", "Equipment status must be available or maintenance.")
    if name == "manage_certification":
        if not isinstance(args["training"], str) or not 1 <= len(args["training"]) <= 100:
            raise Denied("R15", "Choose a valid training requirement.")
        if args["status"] not in ("valid", "revoked"):
            raise Denied("R15", "Certification status must be valid or revoked.")
        _instant(args["expires_at"], invalid_code="R15")


def _instant(value, *, invalid_code="R14"):
    if not isinstance(value, str) or len(value) > 48:
        raise Denied(invalid_code, "A timestamp with a UTC offset is required.")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise Denied(invalid_code, "A timestamp with a UTC offset is required.") from None
    if parsed.tzinfo is None:
        raise Denied(invalid_code, "A timestamp with a UTC offset is required.")
    return parsed.astimezone(UTC)


def _public(record):
    return {key: value for key, value in record.items() if not key.startswith("_")}


def _record(store, expected, kind, record_id):
    record = store.get(kind, record_id)
    expected[kind, record_id] = record["_v"] if record is not None else None
    return record


def _require(record, code, message):
    if record is None:
        raise Denied(code, message)
    return record


def _registry():
    return json.loads((Path(__file__).resolve().parents[1] / "policies" / "registry.json").read_text())


def _supervisor_read(store, name, scope):
    if name == "supervised_training":
        equipment_training = {
            item["id"]: item["training"] for item in store.list("equipment") if item["id"] in scope
        }
        training_in_scope = {
            (item["user_id"], equipment_training[item["equipment_id"]])
            for kind in ("approvals", "bookings")
            for item in store.list(kind)
            if item["equipment_id"] in equipment_training
        }
        records = [
            item for item in store.list("certs")
            if (item["user_id"], item["training"]) in training_in_scope
        ]
    else:
        kind = "approvals" if name == "supervisor_queue" else "bookings"
        records = [item for item in store.list(kind) if item["equipment_id"] in scope]

    users = {item["id"]: item["name"] for item in store.list("users")}
    return [
        {**_public(item), "student_name": users.get(item["user_id"], "Unknown student")}
        for item in records
    ]


def _supervisor_write(store, audit, actor, name, args, now, expected, writes):
    record_id = args["approval_id"]
    approval = _record(store, expected, "approvals", record_id)
    if approval is None or approval["equipment_id"] not in actor["scope"] or approval["user_id"] == actor["id"]:
        raise Denied("R13", "This approval is outside your supervisory scope.")
    audit.stage("Supervisor scope verified", policy="R13")
    required_status = "approved" if name == "revoke" else "pending"
    if approval["status"] != required_status:
        raise Denied("R06", "The approval is no longer in a state that permits this action.")
    if name == "approve":
        equipment = _require(_record(store, expected, "equipment", approval["equipment_id"]), "R13", "Equipment is unavailable.")
        if not equipment["restricted"]:
            raise Denied("R13", "This equipment does not require supervisor approval.")
        if equipment["status"] != "available":
            raise Denied("R09", "This equipment is under maintenance.")
        student = _require(_record(store, expected, "users", approval["user_id"]), "R13", "The student account is unavailable.")
        if not student["active"] or student["role"] != "student":
            raise Denied("R13", "The student account is unavailable.")
        start = _instant(approval["start"])
        end = _instant(approval["end"])
        expiry = min(start, _instant(approval["expires_at"])) if approval.get("expires_at") else start
        if expiry <= now:
            raise Denied("R06", "The approval request has expired.")
        cert = _record(store, expected, "certs", f'{student["id"]}#{equipment["training"]}')
        if cert is None or cert["status"] != "valid" or _instant(cert["expires_at"]) < end:
            raise Denied("R02", "The student needs a certification valid through the booking.")
        audit.stage("Student certification verified", policy="R02")

    status = {"approve": "approved", "reject": "rejected", "revoke": "revoked"}[name]
    updated = {
        **approval,
        "status": status,
        "reviewer_id": actor["id"],
        "reviewed_at": now.isoformat(),
    }
    if name == "approve":
        updated["expires_at"] = expiry.isoformat()
    audit.stage("Approval state verified", policy="R06")
    writes["approvals", record_id] = updated
    return _public(updated)


def _safe_audit(event):
    fields = ("id", "actor_id", "tool", "ok", "code", "message", "at", "trace", "source")
    return {field: event[field] for field in fields if field in event}


def _admin_read(store, name):
    if name == "list_users":
        return [_public(user) for user in store.list("users")]
    if name == "policy_registry":
        return _registry()
    events = store.list("audit")
    if name == "audit_log":
        return [_safe_audit(item) for item in sorted(events, key=lambda item: item["at"], reverse=True)]
    return {
        "equipment": [_public(item) for item in store.list("equipment")],
        "users": len(store.list("users")),
        "bookings": len(store.list("bookings")),
        "approvals": len(store.list("approvals")),
        "audit_events": len(events),
        "denials": sum(not item["ok"] for item in events),
        "health": "operational",
    }


def _manage_user(store, actor, args, expected, writes):
    user = _require(_record(store, expected, "users", args["user_id"]), "R11", "No matching user.")
    updated = {**user, **{key: args[key] for key in OPTIONAL["manage_user"] if key in args}}
    if user["id"] == actor["id"] and (not updated["active"] or updated["role"] != "admin"):
        raise Denied("R05", "An administrator cannot disable or demote their own account.")

    if updated["role"] != "supervisor":
        if args.get("scope"):
            raise Denied("R13", "Equipment scope is available only for supervisors.")
        updated["scope"] = []
    else:
        for equipment_id in updated["scope"]:
            _require(_record(store, expected, "equipment", equipment_id), "R13", "A scoped equipment record does not exist.")

    _record(store, expected, *ADMIN_LOCK)
    if user["active"] and user["role"] == "admin" and (not updated["active"] or updated["role"] != "admin"):
        if not any(
            item["id"] != user["id"] and item["active"] and item["role"] == "admin"
            for item in store.list("users")
        ):
            raise Denied("R05", "Keep at least one active administrator.")
    writes[ADMIN_LOCK] = {"id": ADMIN_LOCK[1]}
    writes["users", user["id"]] = updated
    return _public(updated)


def _admin_write(store, actor, name, args, now, expected, writes):
    if name == "manage_user":
        return _manage_user(store, actor, args, expected, writes)
    if name == "manage_equipment":
        item = _require(_record(store, expected, "equipment", args["equipment_id"]), "R09", "No matching equipment.")
        updated = {**item, **{key: args[key] for key in OPTIONAL[name] if key in args}}
        if "max_minutes" in args and updated["max_minutes"] > (item["closes"] - item["opens"]) * 60:
            raise Denied("R03", "The maximum cannot be longer than the equipment's operating day.")
        writes["equipment", item["id"]] = updated
        return _public(updated)

    user_id = args["user_id"]
    _require(_record(store, expected, "users", user_id), "R11", "No matching user.")
    training = args["training"]
    if not any(item["training"] == training for item in store.list("equipment")):
        raise Denied("R02", "This training requirement does not exist.")
    expires = _instant(args["expires_at"], invalid_code="R15")
    if args["status"] == "valid" and expires <= now:
        raise Denied("R02", "A valid certification needs a future expiry.")
    record_id = f"{user_id}#{training}"
    _record(store, expected, "certs", record_id)
    updated = {
        "id": record_id,
        "user_id": user_id,
        "training": training,
        "expires_at": expires.isoformat(),
        "status": args["status"],
    }
    writes["certs", record_id] = updated
    return updated


def execute(store, actor_id, name, args, *, now=None):
    """Authorize a human action using a server-verified actor and persist its audit."""
    now = now or datetime.now(UTC)
    for _ in range(3):
        audit = Audit(store, actor_id, name, source="human")
        expected, writes = {}, {}
        try:
            actor = _record(store, expected, "users", actor_id)
            if actor is None or not actor["active"]:
                raise Denied("R11", "Sign in with an active account.")
            role = actor["role"]
            inventory = {"admin": ADMIN, "supervisor": SUPERVISOR}.get(role, {})
            if name not in inventory:
                raise Denied("R11", "Your role cannot perform this action.")
            audit.stage("Human role verified", policy="R11")
            _validate(name, args, inventory[name])
            if role == "supervisor":
                if name in {"approve", "reject", "revoke"}:
                    data = _supervisor_write(store, audit, actor, name, args, now, expected, writes)
                else:
                    data = _supervisor_read(store, name, actor["scope"])
                    audit.stage("Supervisor scope applied", policy="R13")
            elif name.startswith("manage_"):
                data = _admin_write(store, actor, name, args, now, expected, writes)
            else:
                data = _admin_read(store, name)
            audit.stage("Validated human operation", policy="R12")
            return audit.finish(True, "OK", "The operation succeeded.", data, expected=expected, writes=writes)
        except Denied as error:
            audit.stage("Operation blocked", status="blocked", policy=error.code, reason=str(error))
            try:
                return audit.finish(False, error.code, str(error))
            except Exception:
                return failure_receipt(audit)
        except Conflict:
            continue
        except Exception:
            return failure_receipt(audit)
    try:
        audit.stage("Transaction changed", status="blocked", policy="R14", reason="The records changed during this operation.")
        return audit.finish(False, "R14", "The records changed. Refresh and try again.")
    except Exception:
        return failure_receipt(audit)
