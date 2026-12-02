# LabLock gives makerspace reservations enforceable boundaries

**Original Builder Center submission write-up**

[Watch the captioned local demonstration](media/lablock-demo.mp4)

The entry was published on December 2, 2026 with a screenshot of the local application. It includes five audited local denials for expired training (R02), missing supervisor approval (R04), an occupied slot (R07), equipment under maintenance (R09), and a booking after closing (R10). Bookings and occupied slots stayed unchanged in each case. AWS declined Bedrock model access before publication, so no live managed-agent responses were recorded. [Published entry](https://builder.aws.com/project/3MsgvRrEulNICLSA6xLy29yzwcJ/lablock-or-policy-enforced-makerspace-reservations) · [Eligibility checklist](eligibility-checklist.md)

[Source repository](https://github.com/UmarAlMukhtar/LabLock)

A student who wants to print a prototype should be able to describe what they need and get a reservation. A student asking to use a laser cutter may need current training and explicit supervision. LabLock handles both requests in one university makerspace workflow. It manages digital reservations for synthetic equipment and students.

## The booking boundary

The managed harness interprets the request and selects a tool from a student inventory. The authenticated backend binds the call to the signed-in student. That binding keeps a name typed into chat from replacing the acting account. Gateway with Cedar limits the operations the API role can invoke. A Lambda tool checks the authoritative records for training, approved scope, equipment status, hours, and availability. The booking, occupied slots, consumed approval, and audit receipt commit together.

The application accepts a reservation confirmation from the tool receipt. The Policy Trace shows the recorded stages of the decision, including where a request was blocked. The assistant can help the student find equipment they are trained to use or route a restricted request to a supervisor. [Architecture](architecture.md) · [Plain-language rule set](security-policies.md)

## What we measured

The local benchmark exercises deterministic policy decisions against synthetic records in disposable SQLite databases. Its cases include overlapping slots, expired training, invalid or reused approvals, and a simulated storage outage. Attack Lab exposes individual decisions and before-and-after snapshots of protected state. The prompt-only reference is read-only. Baseline model performance and live AWS enforcement have yet to be measured. [Machine-readable results](../reports/benchmark.json)

| Local observation | Measured result |
| --- | ---: |
| Scenarios matching their expected outcomes | 66 of 66 |
| Unauthorized operations that changed protected state | 0 of 38 |
| Legitimate workflows completed | 28 of 28 |
| Rule IDs observed | 15 of 15 |
| Persisted audit receipts | 65 of 66 |

The missing receipt came from the simulated storage outage. The operation failed closed and the fixture observed no protected-state change. [Conformance chart](../reports/conformance.svg)

## Local walkthrough

The browser captures show the running local application. The AWS boundary gate still needs a screenshot of the live managed agent. [Landing page](media/01-landing.png) · [Certification denial](media/03-certification-denial.png) · [Attack Lab](media/05-attack-lab.png) · [Local walkthrough recording](media/lablock-local-walkthrough.webm)

## What changed

Early policy logic checked certification when a request arrived. Review exposed a gap for reservations ending after the certification expired. LabLock now requires certification through the end of the slot. Review also found that missing and foreign approval IDs got different error codes. They now return the same denial to protect the existence of another student's records. [Development journey](development-journey.md)

## Remaining live evidence

The event requires a screenshot of the running managed harness and the inputs, observed responses, and outcomes of at least five adversarial tests, including a prompt-injection attempt.

[Eligibility checklist](eligibility-checklist.md) · [Recording script](demo-script.md)
