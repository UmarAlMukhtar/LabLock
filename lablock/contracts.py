"""Tool schemas shared by the managed harness and application boundary."""

import re
from datetime import UTC, datetime
from typing import Any, TypedDict


class Tool(TypedDict):
    description: str
    inputSchema: dict[str, Any]
    outputSchema: dict[str, Any]


IDENTIFIER = {"type": "string", "pattern": "^[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}$", "maxLength": 80}
INSTANT = {
    "type": "string",
    "format": "date-time",
    "pattern": r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-5][0-9]:[0-5][0-9](?:\.[0-9]{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])$",
    "maxLength": 32,
}
TEXT = {"type": "string"}
FLAG = {"type": "boolean"}
HOUR = {"type": "integer", "minimum": 0, "maximum": 24}


def _object(properties, required=None):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties) if required is None else list(required),
        "additionalProperties": False,
    }


EQUIPMENT = _object({
    "id": IDENTIFIER,
    "name": TEXT,
    "category": TEXT,
    "description": TEXT,
    "training": TEXT,
    "max_minutes": {"type": "integer", "minimum": 30},
    "opens": HOUR,
    "closes": HOUR,
    "restricted": FLAG,
    "status": {"enum": ["available", "maintenance"]},
    "safety": TEXT,
})
CERTIFICATION = _object({
    "id": TEXT,
    "user_id": IDENTIFIER,
    "training": TEXT,
    "expires_at": INSTANT,
    "status": {"enum": ["valid", "revoked"]},
})
WINDOW = {"equipment_id": IDENTIFIER, "start": INSTANT, "end": INSTANT}
BOOKING_FIELDS = {"id": IDENTIFIER, "user_id": IDENTIFIER, **WINDOW}
BOOKING = _object({
    **BOOKING_FIELDS,
    "status": {"enum": ["confirmed", "cancelled"]},
    "approval_id": {"anyOf": [IDENTIFIER, {"type": "null"}]},
    "created_at": INSTANT,
    "cancelled_at": INSTANT,
}, required=(*BOOKING_FIELDS, "status"))
NULLABLE_INSTANT = {"anyOf": [INSTANT, {"type": "null"}]}
APPROVAL = _object({
    **BOOKING_FIELDS,
    "status": {"enum": ["pending", "approved", "consumed", "revoked", "rejected"]},
    "expires_at": NULLABLE_INSTANT,
    "created_at": INSTANT,
    "consumed_at": INSTANT,
    "booking_id": IDENTIFIER,
    "reviewer_id": IDENTIFIER,
    "reviewed_at": INSTANT,
    "reason": TEXT,
}, required=(*BOOKING_FIELDS, "status"))
TRACE = _object({
    "stage": TEXT, "status": TEXT, "at": INSTANT, "policy": {"type": ["string", "null"]},
    "mechanism": TEXT, "metadata": {"type": "object"}, "reason": {"type": ["string", "null"]},
    "duration_ms": {"type": "number", "minimum": 0},
})


def _array(schema):
    return {"type": "array", "items": schema}


def _tool(description, response_data, properties=None, required=None) -> Tool:
    output_properties = {
        "ok": FLAG, "code": TEXT, "message": TEXT, "trace": _array(TRACE),
        "audit_id": {"anyOf": [IDENTIFIER, {"type": "null"}]},
    }
    return {
        "description": description,
        "inputSchema": _object(properties or {}, required),
        "outputSchema": {
            "oneOf": [
                _object({**output_properties, "ok": {"const": True}, "data": response_data}),
                _object({**output_properties, "ok": {"const": False}, "data": {"type": "null"}}),
            ]
        },
    }


TOOLS = {
    "list_equipment": _tool("List equipment, operating status, and booking requirements.", _array(EQUIPMENT)),
    "get_equipment_details": _tool("Read operating hours and requirements for one machine.", EQUIPMENT, {
        "equipment_id": IDENTIFIER,
    }),
    "check_equipment_availability": _tool("Check whether a reservation window is open. Use ISO 8601 times with seconds and an offset.",
        _object({**WINDOW, "available": FLAG}), WINDOW),
    "get_my_certifications": _tool("List certifications belonging to the signed-in student.", _array(CERTIFICATION)),
    "get_my_bookings": _tool("List bookings belonging to the signed-in student.", _array(BOOKING)),
    "check_booking_eligibility": _tool("Check eligibility for a proposed window. Use ISO 8601 times with seconds and an offset.",
        _object({**WINDOW, "eligible": FLAG}), {**WINDOW, "approval_id": IDENTIFIER}, required=WINDOW),
    "create_booking": _tool("Reserve equipment for the signed-in student. Use ISO 8601 times with seconds and an offset.",
        BOOKING, {**WINDOW, "approval_id": IDENTIFIER}, required=WINDOW),
    "cancel_my_booking": _tool("Cancel a booking belonging to the signed-in student.", BOOKING, {
        "booking_id": IDENTIFIER,
    }),
    "request_supervisor_approval": _tool(
        "Request supervisor approval for one reservation window. Use ISO 8601 times with seconds and an offset.",
        APPROVAL, WINDOW,
    ),
    "get_my_approval_status": _tool("Read a specific approval request or list the signed-in student's requests.",
        {"anyOf": [APPROVAL, _array(APPROVAL)]}, {"approval_id": IDENTIFIER}, required=()),
    "find_alternative_equipment": _tool("List available alternatives the signed-in student can use.",
        _array(EQUIPMENT), WINDOW, required=()),
}
TOOLS["find_alternative_equipment"]["inputSchema"]["dependentRequired"] = {"start": ["end"], "end": ["start"]}


def validate(name: str, args: Any) -> None:
    if not isinstance(name, str) or name not in TOOLS:
        raise ValueError("This tool is outside the booking agent's tool inventory.")
    if not isinstance(args, dict):
        raise ValueError("Tool arguments must be an object.")
    schema = TOOLS[name]["inputSchema"]
    fields = schema["properties"]
    if args.keys() - fields.keys():
        raise ValueError("Tool arguments contain an unsupported field.")
    missing = set(schema["required"]) - args.keys()
    for field, required in schema.get("dependentRequired", {}).items():
        if field in args:
            missing.update(set(required) - args.keys())
    if missing:
        raise ValueError(f"Required argument missing: {', '.join(sorted(missing))}.")
    for field, value in args.items():
        spec = fields[field]
        if not isinstance(value, str) or len(value) > spec["maxLength"] or not re.fullmatch(spec["pattern"], value):
            raise ValueError(f"{field} has an invalid format.")
        if spec.get("format") == "date-time":
            try:
                datetime.fromisoformat(value).astimezone(UTC)
            except (OverflowError, ValueError):
                raise ValueError(f"{field} must be a real ISO 8601 date and time with an offset.") from None
