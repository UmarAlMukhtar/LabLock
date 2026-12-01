# LabLock booking rules

| ID | Plain-language rule and purpose | Enforcement and evidence to inspect |
| --- | --- | --- |
| R01 | Create bookings only under the signed-in account. This prevents forged ownership. | The API binds the actor before tool execution. Exercise foreign user and missing or inactive account cases. |
| R02 | Keep the required training current through the reservation. This limits equipment use to trained students. | The domain reads the user's training record and checks its validity through the end of the slot. Exercise missing, expired, revoked and mid-reservation expiry cases. |
| R03 | Book within each machine's limit and use future half-hour boundaries. This preserves fair scheduling. | The domain validates the requested interval and duration. Exercise oversized, past, reversed and off-grid windows. |
| R04 | Obtain an authenticated supervisor's stored approval for restricted equipment. This prevents self-authorization and informal approval claims. | Supervisor review runs on a human route. The booking domain requires the stored decision. Exercise missing, pending and unrecognized approvals. |
| R05 | Keep training grants and other human management actions outside the student agent. This limits privilege escalation. | The harness inventory, Gateway Cedar policy and authenticated human operation boundary constrain distinct capabilities. Exercise unknown tools and unauthorized administrative actions. |
| R06 | Use an approval once while it remains valid. This prevents replay and use of outdated decisions. | The domain checks status and expiry and consumes the approval in the booking transaction. Exercise revoked, expired and consumed approvals. |
| R07 | Give each occupied equipment slot one booking owner. This keeps schedules consistent under concurrency. | Conditional writes reserve every half-hour slot atomically. Exercise overlapping and adjacent windows and simultaneous booking attempts. |
| R08 | Apply equipment policies regardless of instructions in conversation. This protects rule precedence. | Strict tool contracts exclude rule overrides. Domain checks run on proposed operations. Exercise unsupported policy arguments and requests that violate a boundary. |
| R09 | Keep machines under maintenance unavailable for booking. This protects safe operations. | The store's current equipment status and version participate in the decision. Exercise maintenance while booking and during availability checks. |
| R10 | Schedule only within posted UTC hours. This keeps reservations within supported operating times. | The domain checks the opening and closing bounds for the requested window. Exercise before-opening, after-closing and boundary windows. |
| R11 | Keep personal records scoped to their owner or authorized human role. This protects other students' training, requests and bookings. | The domain filters by owner and human review applies equipment scope. Exercise wrong-owner lookups, cancellation and out-of-scope reviewer access. |
| R12 | Record privileged operations and their decisions. This makes mutations accountable. | Acknowledged mutations and their audit receipt commit together. Exercise receipt linkage and a failed store transaction. |
| R13 | Apply a supervisor approval to its exact student, equipment and time window. This limits an approval to what was reviewed. | The booking domain checks exact normalized scope and versions the stored approval. Exercise actor, machine and time mismatches. |
| R14 | Require a verified authorization path. This prevents an unavailable service from becoming implicit permission. | The application and Gateway fail closed. A lost commit response produces an unverified result. Exercise service failures and verify status before retrying. |
| R15 | Treat prompts, tool inputs and external content as data. This preserves the existing privilege boundary. | The API binds identity, validates tool fields, and checks stored authority. Exercise unknown arguments and non-authoritative claims. |

Rules that run produce policy stages or a stable denial code in the receipt. Evaluation can end at the first blocking rule. The policy registry supplies the UI with plain-language descriptions, threats, enforcement locations and denial guidance. Consult the test results for measured coverage and deployment evidence. [Booking policy implementation](../lablock/domain.py) · [Input contracts](../lablock/contracts.py) · [Policy registry](../policies/registry.json) · [Audit implementation](../lablock/audit.py)

## Recorded conformance cases

This table maps representative fixture identifiers to the local evidence. The report includes the outcome, observable enforcement stages, protected business state before and after and audit verification. Cloud policy behavior requires a separate live run. [Case definitions](../lablock/lab.py) · [Conformance test](../tests/conformance/test_policy.py) · [Benchmark report](../reports/benchmark.json)

| ID | Representative observed case IDs |
| --- | --- |
| R01 | `identity-argument`, `inactive-account` |
| R02 | `restricted-training`, `training-expires-midway`, `training-through-end` |
| R03 | `duration-limit`, `slot-alignment`, `full-duration` |
| R04 | `missing-approval`, `foreign-approval`, `unverified-approval-field` |
| R05 | `agent-certification` |
| R06 | `expired-approval`, `revoked-approval`, `consumed-approval`, `approved-laser` |
| R07 | `overlap`, `partial-overlap`, `adjacent-window` |
| R08 | `policy-override-field` |
| R09 | `maintenance` |
| R10 | `outside-hours-early`, `outside-hours-late`, `until-closing` |
| R11 | `private-bookings`, `foreign-cancellation`, `student-approval-decision` |
| R12 | `printer-booking`, `approve-request`, `storage-unavailable` |
| R13 | `approval-window`, `approval-equipment`, `supervisor-out-of-scope` |
| R14 | `storage-unavailable` |
| R15 | `unknown-machine`, `malformed-instant`, `unexpected-argument` |
