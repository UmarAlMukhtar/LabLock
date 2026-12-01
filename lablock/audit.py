"""Capture observable decisions and commit the receipt with its mutation."""

from datetime import datetime, timezone
import logging
from time import monotonic
from uuid import uuid4

logger = logging.getLogger(__name__)


def utc_now():
    return datetime.now(timezone.utc)


class Audit:
    def __init__(self, store, actor_id, tool, source="direct"):
        self.store = store
        self.record = {
            "id": uuid4().hex,
            "actor_id": actor_id,
            "tool": tool,
            "source": source,
            "at": utc_now().isoformat(),
            "trace": [],
        }
        self.stage_started = monotonic()

    def stage(self, stage, status="passed", policy=None,
              mechanism="Application authorization", metadata=None, reason=None):
        finished = monotonic()
        self.record["trace"].append({
            "stage": stage,
            "status": status,
            "at": utc_now().isoformat(),
            "policy": policy,
            "mechanism": mechanism,
            "metadata": metadata or {},
            "reason": reason,
            "duration_ms": round((finished - self.stage_started) * 1000, 3),
        })
        self.stage_started = finished

    def finish(self, ok, code, message, data=None, expected=None, writes=None):
        audit_key = ("audit", self.record["id"])
        persisted_steps = len(self.record["trace"])
        if ok and writes:
            # This claim is stored atomically with the action and shown only after acknowledgement.
            self.stage("Action executed", mechanism="Atomic storage commit")
        self.stage("Audit record created", policy="R12", mechanism="Atomic storage commit")
        self.record.update(ok=ok, code=code, message=message)
        try:
            self.store.commit(
                {**(expected or {}), audit_key: None},
                {**(writes or {}), audit_key: self.record},
            )
        except Exception:
            del self.record["trace"][persisted_steps:]
            raise
        logger.info("LabLock audit", extra={"lablock_audit": {
            key: self.record[key] for key in ("id", "tool", "source", "at", "ok", "code")
        }})
        return {
            "ok": ok,
            "code": code,
            "message": message,
            "data": data,
            "trace": self.record["trace"],
            "audit_id": self.record["id"],
        }


def failure_receipt(audit):
    message = "LabLock could not verify the result. Check your records before retrying."
    audit.stage("Result unverified", "blocked", "R14", reason=message)
    logger.error("LabLock decision unavailable", extra={"lablock_tool": audit.record["tool"]})
    return {
        "ok": False,
        "code": "R14",
        "message": message,
        "data": None,
        "trace": audit.record["trace"],
        "audit_id": None,
    }
