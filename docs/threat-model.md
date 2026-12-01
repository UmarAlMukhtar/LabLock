# LabLock threat model

Scope covers the browser, local and AWS API entry points, the managed-harness callback, Gateway and its private Lambda target, and the reservation, approval and audit stores. The cloud sections describe the source design pending a live deployment check. The models, requests and fixture data all concern synthetic makerspace reservations.

## Assets and trust boundaries

| Asset | Boundary |
| --- | --- |
| Session, Cognito claims and LabLock membership | Browser input stops at the local session check or HTTP API JWT authorizer. The API looks up the mapped active membership before privileged routes run. |
| Student booking, training and approval records | The domain verifies ownership or supervisor equipment scope before returning data or applying a change. |
| Tool definitions and execution identity | User text goes to the configured harness. Proposals cross back to the API as untrusted parameters. The API signs the Gateway call with its AWS role and supplies the actor separately. |
| Equipment availability and approval integrity | Application checks cross into storage as version and absence conditions. A transaction binds record changes to occupancy and audit records. |
| Evidence and telemetry | Application receipts are written to the audit partition. Operational logging records selected fields and omits raw request bodies. |

[API boundary](../lablock/api.py) · [Session implementation](../lablock/auth.py) · [Harness](../agent/runtime.py) · [Gateway target](../infrastructure/target.py) · [Storage boundary](../lablock/store.py)

## Main abuse paths

| Threat and impact | Priority | Controls and evidence to verify |
| --- | --- | --- |
| A student or untrusted message supplies a different account identifier or claims elevated authority. An incorrect identity would expose private records or create a booking for someone else. | High. An ordinary account can supply arbitrary request text. | Bind membership at the API, reject identity fields from tool proposals, enforce ownership in the domain, and exercise wrong-owner and human-role conformance cases. |
| Untrusted content asks the assistant to grant training, approve a booking, or act on a claimed exception. Unauthorized writes can change booking or certification state. | High. Prompts are directly exposed to users and model behavior varies. | Restrict the harness inventory, enforce scoped Gateway actions, validate the proposal schema, and derive authority from stored records. Verify the deployed Guardrails and Cedar decisions independently of local application checks. |
| A restricted booking uses an expired, consumed, revoked or mismatched approval. | High. Approval scope and liveness affect who may book constrained equipment. | Verify the stored decision against actor, equipment and exact window, then conditionally consume it with the booking. Check lifecycle boundaries and concurrent use in the suite. |
| Concurrent reservations read free time before either request commits. Both could claim the same slot without storage conditions. | High. Simultaneous requests are normal usage. | Use canonical half-hour occupancy keys, guard each absent slot and commit the whole reservation with its audit entry. Check concurrent requests and cancellation behavior in the local store. |
| Authorization or storage becomes unavailable during a request. A retry after a response loss risks repeating a completed change. | High. A lost acknowledgment leaves the caller uncertain about the committed state. | Fail closed before execution when required checks are unavailable. Preserve actual receipts and treat missing results as unverified. Consult current records before retrying. |
| An account repeatedly calls expensive chat or audit routes and increases costs or degrades availability. | Medium. Bounded turns limit individual calls and aggregate load depends on deployment settings. | Bound message size and harness tool rounds. Verify deployed service timeouts and throttling, CloudWatch retention, and explicit cost limits before opening broad access. |

## Residual limits

IAM grants for the API role and the private target are part of the trusted service boundary. A compromised deployment principal or a broad target invocation grant could violate assumptions made by Cedar and the target handler. The application audit partition provides transaction integrity rather than storage-level immutability against infrastructure operators. Monitoring controls and live permission checks are deployment evidence. [Cedar rule](../policies/cedar/student-tools.cedar) · [Audit implementation](../lablock/audit.py)
