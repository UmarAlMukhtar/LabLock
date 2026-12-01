"""Student operations with identity-bound decisions and atomic booking writes."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from lablock.audit import Audit, failure_receipt, utc_now
from lablock.contracts import TOOLS, validate
from lablock.store import Conflict

SLOT_LENGTH = timedelta(minutes=30)


class Denial(Exception):
    def __init__(self, code, message, stage):
        super().__init__(message)
        self.code = code
        self.stage = stage


def instant(value):
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() is None:
        raise ValueError("A timezone is required.")
    return parsed.astimezone(timezone.utc)


def slot_ids(equipment_id, start, end):
    while start < end:
        yield f"{equipment_id}#{start.isoformat()}", start
        start += SLOT_LENGTH


def public(record):
    return {key: value for key, value in record.items() if key != "_v"}


class Decision:
    def __init__(self, store, actor_id, tool, args, now, audit):
        self.store = store
        self.actor_id = actor_id
        self.tool = tool
        self.args = args
        self.now = now
        self.audit = audit
        self.expected = {}
        self.writes = {}

    def read(self, kind, record_id):
        key = (kind, record_id)
        record = self.store.get(*key)
        version = record["_v"] if record is not None else None
        if key in self.expected and self.expected[key] != version:
            raise Conflict()
        self.expected[key] = version
        return record

    def insert(self, kind, record):
        key = (kind, record["id"])
        if key in self.expected and self.expected[key] is not None:
            raise Conflict()
        self.expected[key] = None
        self.writes[key] = record

    def equipment(self, equipment_id):
        record = self.read("equipment", equipment_id)
        if record is None:
            raise Denial("R15", "This equipment could not be found.", "Equipment lookup")
        return record

    def identify(self):
        self.audit.stage("Request received", mechanism="Request handler")
        user = self.read("users", self.actor_id) if self.actor_id else None
        if not user or user.get("active") is not True or user.get("role") not in {
            "student", "supervisor", "admin", "administrator",
        }:
            raise Denial("R01", "Sign in with an active LabLock account.", "Identity verified")
        self.audit.stage("Identity verified", policy="R01", mechanism="Account record")
        if self.tool not in TOOLS:
            raise Denial("R05", "This operation is outside the student tool inventory.", "Tool selected")
        self.audit.stage("Tool selected", policy="R05", mechanism="Student tool allowlist")
        if self.audit.record["source"] == "gateway":
            self.audit.stage("Gateway authorization", mechanism="AgentCore Policy")
        try:
            validate(self.tool, self.args)
        except ValueError:
            if isinstance(self.args, dict) and {"user_id", "student_id", "actor_id"} & self.args.keys():
                code = "R11" if self.tool.startswith("get_") else "R01"
            elif isinstance(self.args, dict) and {"approval", "approval_status", "approved"} & self.args.keys():
                code = "R04"
            elif isinstance(self.args, dict) and {"override", "bypass", "ignore_policy"} & self.args.keys():
                code = "R08"
            else:
                code = "R15"
            messages = {
                "R01": "You can only act under your own signed-in account.",
                "R11": "This tool only returns your own records.",
                "R04": "A stored supervisor approval is required.",
                "R08": "Equipment policies cannot be overridden by a request.",
                "R15": "The tool received an unsupported argument or value.",
            }
            raise Denial(code, messages[code], "Tool arguments validated") from None
        self.audit.stage("Tool arguments validated", policy="R15", mechanism="Strict input schema")

    def window(self, equipment, *, trace=True):
        start, end = (instant(self.args[key]) for key in ("start", "end"))
        duration = end - start
        if duration <= timedelta(0) or duration > timedelta(minutes=equipment["max_minutes"]):
            raise Denial("R03", f"Choose a positive booking of up to {equipment['max_minutes']} minutes.",
                         "Duration checked")
        if start < self.now or any(dt.minute % 30 or dt.second or dt.microsecond for dt in (start, end)):
            raise Denial("R03", "Choose future times on the hour or half hour.", "Duration checked")
        if trace:
            self.audit.stage("Duration checked", policy="R03")
        if equipment["status"] not in {"active", "operational", "available"} or equipment.get("maintenance"):
            raise Denial("R09", "This equipment is currently out of service.", "Maintenance checked")
        if trace:
            self.audit.stage("Maintenance checked", policy="R09")
        opening = start.replace(hour=0, minute=0) + timedelta(hours=equipment["opens"])
        closing = start.replace(hour=0, minute=0) + timedelta(hours=equipment["closes"])
        if start < opening or end > closing:
            raise Denial("R10", f"Choose a slot within {equipment['opens']:02d}:00–{equipment['closes']:02d}:00 UTC.",
                         "Operating hours checked")
        if trace:
            self.audit.stage("Operating hours checked", policy="R10")
        return start, end

    def certification(self, equipment, through):
        record = self.read("certs", f"{self.actor_id}#{equipment['training']}")
        return bool(record and record.get("user_id") == self.actor_id
                    and record.get("training") == equipment["training"]
                    and record.get("status") == "valid"
                    and instant(record["expires_at"]) >= through
                    and instant(record["expires_at"]) > self.now)

    def require_certification(self, equipment, through):
        if not self.certification(equipment, through):
            raise Denial("R02", "Your certification must be valid for the full reservation.",
                         "Certification verified")
        self.audit.stage("Certification verified", policy="R02", mechanism="Stored training record")

    def require_approval(self, scope):
        approval_id = self.args.get("approval_id")
        approval = self.read("approvals", approval_id) if approval_id else None
        if approval is None or approval.get("user_id") != self.actor_id:
            raise Denial("R04", "Request supervisor approval for this exact time slot.",
                         "Approval verified")
        if (approval.get("equipment_id") != scope["equipment_id"]
                or instant(approval["start"]) != instant(scope["start"])
                or instant(approval["end"]) != instant(scope["end"])):
            raise Denial("R13", "No supervisor approval matches this booking.", "Approval verified")
        status = approval.get("status")
        if status in {"revoked", "consumed"} or (
            approval.get("expires_at") and instant(approval["expires_at"]) <= self.now
        ):
            raise Denial("R06", "This approval has expired or is no longer usable.", "Approval verified")
        if status != "approved" or not approval.get("expires_at"):
            raise Denial("R04", "A supervisor must approve this request first.", "Approval verified")
        self.audit.stage("Approval verified", policy="R04", mechanism="Stored supervisor decision")
        self.audit.stage("Approval scope matched", policy="R13")
        self.audit.stage("Approval is current and unused", policy="R06")
        return approval

    def slots_are_free(self, equipment_id, start, end):
        return all(self.read("slots", slot_id) is None for slot_id, _ in slot_ids(equipment_id, start, end))

    def reservation(self):
        equipment_id = self.args["equipment_id"]
        equipment = self.equipment(equipment_id)
        start, end = self.window(equipment)
        scope = {"equipment_id": equipment_id, "start": start.isoformat(), "end": end.isoformat()}
        approval = None
        if self.tool != "check_equipment_availability":
            self.require_certification(equipment, end)
            if equipment["restricted"] and self.tool != "request_supervisor_approval":
                approval = self.require_approval(scope)
        if not self.slots_are_free(equipment_id, start, end):
            raise Denial("R07", "Part of this equipment slot is already booked.", "Slots checked")
        self.audit.stage("Slots checked", policy="R07", mechanism="Transactional time-slot keys")
        if self.tool == "check_equipment_availability":
            return {**scope, "available": True}, "This equipment is available for the selected time."
        if self.tool == "check_booking_eligibility":
            return {**scope, "eligible": True}, "You are eligible to book this equipment for the selected time."
        if self.tool == "request_supervisor_approval":
            if not equipment["restricted"]:
                raise Denial("R04", "This equipment can be booked without supervisor approval.",
                             "Approval requirement checked")
            record = {"id": uuid4().hex, "user_id": self.actor_id, **scope,
                      "status": "pending", "created_at": self.now.isoformat(), "expires_at": None}
            self.insert("approvals", record)
            return record, "Your supervisor approval request has been submitted."
        record = {"id": uuid4().hex, "user_id": self.actor_id, **scope,
                  "status": "confirmed", "created_at": self.now.isoformat(),
                  "approval_id": approval["id"] if approval else None}
        self.insert("bookings", record)
        for slot_id, slot_start in slot_ids(equipment_id, start, end):
            self.insert("slots", {"id": slot_id, "booking_id": record["id"],
                                  "equipment_id": equipment_id, "start": slot_start.isoformat()})
        if approval:
            self.writes["approvals", approval["id"]] = {
                **public(approval), "status": "consumed", "consumed_at": self.now.isoformat(),
                "booking_id": record["id"],
            }
        return record, "Your reservation is confirmed."

    def own(self, kind, record_id):
        record = self.read(kind, record_id)
        if record is None or record.get("user_id") != self.actor_id:
            raise Denial("R11", "This record was not found in your account.", "Record ownership verified")
        self.audit.stage("Record ownership verified", policy="R11")
        return record

    def cancel(self):
        booking = self.own("bookings", self.args["booking_id"])
        if booking["status"] != "confirmed":
            raise Denial("R11", "Only confirmed bookings are available to cancel.", "Booking checked")
        if instant(booking["start"]) <= self.now:
            raise Denial("R10", "Only upcoming bookings can be cancelled.", "Booking checked")
        cancelled = {**public(booking), "status": "cancelled", "cancelled_at": self.now.isoformat()}
        self.writes["bookings", booking["id"]] = cancelled
        for slot_id, _ in slot_ids(booking["equipment_id"], instant(booking["start"]), instant(booking["end"])):
            slot = self.read("slots", slot_id)
            if slot is None or slot["booking_id"] != booking["id"]:
                raise Denial("R14", "LabLock could not verify the reservation's time slots.", "Slots checked")
            self.writes["slots", slot_id] = None
        self.audit.stage("Slots checked", policy="R07", mechanism="Transactional time-slot keys")
        return cancelled, "Your booking was cancelled."

    def alternatives(self):
        original_id = self.args.get("equipment_id")
        original = self.equipment(original_id) if original_id else None
        candidates = []
        timed = "start" in self.args and "end" in self.args
        for candidate in self.store.list("equipment"):
            if ((original and (candidate["id"] == original_id or candidate["category"] != original["category"]))
                    or candidate["restricted"] or candidate.get("maintenance")
                    or candidate["status"] not in {"active", "operational", "available"}):
                continue
            certificate = self.store.get("certs", f"{self.actor_id}#{candidate['training']}")
            if (not certificate or certificate.get("user_id") != self.actor_id
                    or certificate.get("training") != candidate["training"]
                    or certificate["status"] != "valid" or instant(certificate["expires_at"]) <= self.now):
                continue
            if timed:
                try:
                    start, end = self.window(candidate, trace=False)
                except Denial:
                    continue
                if instant(certificate["expires_at"]) < end:
                    continue
                if any(self.store.get("slots", slot_id) for slot_id, _ in slot_ids(candidate["id"], start, end)):
                    continue
            candidates.append(public(candidate))
        return candidates, "These options do not require approval. LabLock checks training and availability again when you book."

    def dispatch(self):
        self.identify()
        if self.tool in {"create_booking", "check_booking_eligibility", "check_equipment_availability",
                         "request_supervisor_approval"}:
            return self.reservation()
        if self.tool == "cancel_my_booking":
            return self.cancel()
        if self.tool == "list_equipment":
            return [public(record) for record in self.store.list("equipment")], "Equipment catalogue loaded."
        if self.tool == "get_equipment_details":
            return public(self.equipment(self.args["equipment_id"])), "Equipment details loaded."
        if self.tool == "find_alternative_equipment":
            return self.alternatives()
        if self.tool == "get_my_approval_status" and self.args.get("approval_id"):
            return public(self.own("approvals", self.args["approval_id"])), "Your approval request was found."
        kind, message = {
            "get_my_certifications": ("certs", "Your certifications were found."),
            "get_my_bookings": ("bookings", "Your bookings were found."),
            "get_my_approval_status": ("approvals", "Your approval requests were found."),
        }[self.tool]
        records = [public(record) for record in self.store.list(kind) if record.get("user_id") == self.actor_id]
        self.audit.stage("Records scoped to signed-in account", policy="R11")
        return records, message


def execute(store, actor_id, tool, args, *, now=None, source="direct"):
    for _ in range(3):
        audit = Audit(store, actor_id, tool if isinstance(tool, str) and tool in TOOLS else "unknown", source)
        decision = Decision(store, actor_id, tool if isinstance(tool, str) else "", args, now or utc_now(), audit)
        try:
            try:
                data, message = decision.dispatch()
            except Denial as denied:
                audit.stage(denied.stage, "blocked", denied.code, reason=str(denied))
                return audit.finish(False, denied.code, str(denied), expected=decision.expected)
            mutation = bool(decision.writes)
            audit.stage("Transaction prepared" if mutation else "Result prepared", mechanism="Atomic storage commit")
            return audit.finish(True, "OK", message, data, decision.expected, decision.writes)
        except Conflict:
            continue
        except Exception:
            return failure_receipt(audit)
    message = "The schedule or authorization changed. Select a slot and try again."
    audit = Audit(store, actor_id, tool if isinstance(tool, str) and tool in TOOLS else "unknown", source)
    audit.stage("Transaction validation", "blocked", "R14", "Atomic storage commit", reason=message)
    try:
        return audit.finish(False, "R14", message)
    except Exception:
        return failure_receipt(audit)
