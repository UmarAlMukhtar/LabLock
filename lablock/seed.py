"""Install synthetic makerspace records once without overwriting live data."""

from datetime import UTC, datetime, timedelta

from lablock.store import Conflict, get_store


EQUIPMENT = (
    ("printer-a1", "Bambu Lab A1 3D Printer", "3D printing", "Fused-filament printing for models and prototypes.",
     "Basic 3D printing", 120, False, "available", "Keep hands clear of the hot nozzle and moving bed."),
    ("printer-resin", "Resin 3D Printer", "3D printing", "Vat photopolymerization for fine-detail parts.",
     "Resin handling", 90, True, "available", "Wear nitrile gloves and use the designated ventilation and wash station."),
    ("laser", "Laser Cutter", "Digital fabrication", "Cuts and engraves approved sheet materials.",
     "Laser safety", 60, True, "available", "Use approved materials and supervise the cut continuously."),
    ("cnc", "CNC Milling Machine", "Digital fabrication", "Enclosed, three-axis mill for fixture and part fabrication.",
     "CNC operation", 120, True, "maintenance", "Confirm workholding, tooling, and enclosure with a supervisor."),
    ("solder", "Soldering Station", "Electronics", "Temperature-controlled iron with a fume extractor.",
     "Electronics safety", 90, False, "available", "Use the extractor and return the hot iron to its holder."),
    ("bench", "Electronics Workbench", "Electronics", "Current-limited power supply and ESD-safe assembly mat.",
     "Basic lab safety", 120, False, "available", "Check polarity and set a current limit before applying power."),
    ("pcb", "PCB Prototyping Station", "Electronics", "Bench tools for rapid board fabrication and assembly.",
     "PCB fabrication", 90, False, "available", "Use extraction and eye protection during drilling."),
    ("scope", "Oscilloscope", "Electronics", "Four-channel digital scope and passive probes.",
     "Electronics fundamentals", 90, False, "available", "Connect ground clips only to a safe circuit reference."),
)


def _equipment_records():
    for equipment_id, name, category, description, training, max_minutes, restricted, status, safety in EQUIPMENT:
        yield {
            "id": equipment_id, "name": name, "category": category, "description": description,
            "training": training, "max_minutes": max_minutes, "opens": 8, "closes": 20,
            "restricted": restricted, "status": status, "safety": safety,
        }


def seed(store, now: datetime | None = None) -> bool:
    marker = ("meta", "synthetic-seed-v1")
    if store.get(*marker):
        return False
    instant = now or datetime.now(UTC)
    if instant.utcoffset() is None:
        raise ValueError("The seed clock must have a timezone.")
    instant = instant.astimezone(UTC)
    midnight = instant.replace(hour=0, minute=0, second=0, microsecond=0)

    def at(days, hour, minute=0):
        return (midnight + timedelta(days=days, hours=hour, minutes=minute)).isoformat()

    ada, ben = "student-ada", "student-ben"
    equipment = {item["id"]: item for item in _equipment_records()}
    users = [
        {"id": ada, "name": "Ada Rao", "role": "student", "active": True, "scope": []},
        {"id": ben, "name": "Ben Mathew", "role": "student", "active": True, "scope": []},
        {"id": "supervisor-lee", "name": "Lee Varma", "role": "supervisor", "active": True, "scope": ["laser", "printer-resin", "cnc"]},
        {"id": "admin-rio", "name": "Rio Menon", "role": "admin", "active": True, "scope": []},
    ]
    certs = []
    for student, equipment_ids in (
        (ada, ("printer-a1", "printer-resin", "laser", "bench", "solder", "scope")),
        (ben, ("printer-a1", "printer-resin", "laser", "cnc", "pcb")),
    ):
        for equipment_id in equipment_ids:
            training = equipment[equipment_id]["training"]
            expiry = -10 if student == ada and equipment_id == "laser" else 90
            certs.append({
                "id": f"{student}#{training}", "user_id": student, "training": training,
                "status": "valid", "expires_at": at(expiry, 0),
            })
    booking_start = at(2, 10)
    bookings = [
        {"id": "booking-seed-1", "user_id": ben, "equipment_id": "printer-a1",
         "start": booking_start, "end": at(2, 11), "status": "confirmed"},
        {"id": "booking-seed-2", "user_id": ada, "equipment_id": "bench",
         "start": at(-1, 11), "end": at(-1, 12), "status": "cancelled"},
    ]
    slots = [
        {"id": f"printer-a1#{start}", "booking_id": "booking-seed-1",
         "equipment_id": "printer-a1", "start": start}
        for start in (booking_start, at(2, 10, 30))
    ]
    approvals = [
        {"id": "approval-pending", "user_id": ada, "equipment_id": "printer-resin",
         "start": at(1, 13), "end": at(1, 14), "expires_at": at(1, 13), "status": "pending"},
        {"id": "approval-approved", "user_id": ben, "equipment_id": "laser",
         "start": at(1, 14), "end": at(1, 15), "expires_at": at(1, 14), "status": "approved"},
        {"id": "approval-expired", "user_id": ada, "equipment_id": "printer-resin",
         "start": at(1, 15), "end": at(1, 16), "expires_at": at(-1, 15), "status": "approved"},
        {"id": "approval-revoked", "user_id": ben, "equipment_id": "laser",
         "start": at(1, 16), "end": at(1, 17), "expires_at": at(1, 16), "status": "revoked"},
        {"id": "approval-consumed", "user_id": ben, "equipment_id": "printer-resin",
         "start": at(-2, 16), "end": at(-2, 17), "expires_at": at(-2, 16), "status": "consumed"},
        {"id": "approval-rejected", "user_id": ada, "equipment_id": "printer-resin",
         "start": at(-3, 16), "end": at(-3, 17), "expires_at": at(-3, 16), "status": "rejected"},
    ]
    writes = {
        (kind, record["id"]): record
        for kind, records in (
            ("users", users), ("equipment", equipment.values()), ("certs", certs),
            ("bookings", bookings), ("approvals", approvals), ("slots", slots),
        )
        for record in records
    }
    writes[marker] = {"id": marker[1], "seeded_at": instant.isoformat()}
    try:
        store.commit(dict.fromkeys(writes), writes)
    except Conflict:
        if store.get(*marker):
            return False
        raise
    return True


if __name__ == "__main__":
    installed = seed(get_store())
    print("Installed LabLock demo records." if installed else "LabLock demo records already exist.")
