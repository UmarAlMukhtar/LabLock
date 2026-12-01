# LabLock architecture

LabLock manages digital reservations against a synthetic makerspace catalogue. Every reservation is a database record. Physical access and equipment controls are outside the deployment.

## Local application

```mermaid
flowchart LR
    Browser["Next.js workspace"] --> API["Loopback Python API"]
    API --> Session["Local session and active-account check"]
    Session --> Domain["Student booking and human review operations"]
    Domain --> DB[("SQLite reservations, slot locks, approvals and audit")]
    DB --> Trace["Receipts and observable Policy Trace"]
    Session --> Lab["Administrator policy evaluation"]
    Lab --> Fixtures[("Independent temporary SQLite fixtures")]
```

The local entry point supplies isolated demo accounts and an owner-only credentials file. The student interface calls the booking service directly through the authenticated API. Local policy traces represent application decisions. Managed chat requires the AWS deployment. [HTTP entry point](../scripts/local.py) · [Application API](../lablock/api.py) · [Storage](../lablock/store.py)

## AWS deployment design

```mermaid
flowchart LR
    Browser["Next.js workspace"] --> Cognito["Cognito sign-in"]
    Browser --> HTTP["HTTP API and JWT authorizer"]
    HTTP --> API["LabLock API Lambda"]
    API --> Identity["Subject to active membership mapping"]
    Identity --> Harness["AgentCore managed harness and Guardrails"]
    Harness -->|"Inline tool proposal"| API
    Identity -->|"Human operations"| Human["Role and equipment scope checks"]
    API -->|"IAM signed MCP call"| Gateway["AgentCore Gateway and Cedar"]
    Gateway --> Target["Private tool Lambda"]
    Target --> Domain["Strict schema, current records and booking rules"]
    Domain --> DB[("DynamoDB")]
    Human --> DB
    API --> Logs["CloudWatch"]
    Target --> Logs
```

The cloud path is implemented against AWS service contracts and awaits a live account run. The API accepts user text, calls the configured harness, and handles its inline tool proposals. A separate service call signs the allowed Gateway operation and binds the actor derived from the authenticated request. The harness receives the resulting tool status and selected data in its server-owned session. Human review and administration use their own authenticated routes. [Harness adapter](../agent/runtime.py) · [Gateway client](../agent/gateway.py) · [Gateway target](../infrastructure/target.py) · [Cedar template](../policies/cedar/student-tools.cedar)

## Reservation integrity

A booking transaction checks the versions of the relevant identity, equipment, certification and approval records and requires every half-hour occupancy key to be absent. It inserts the booking and all occupied slots, consumes the approval when applicable and adds the audit receipt in one commit. Cancellation conditionally releases the matching booking's slots and records the transition. The DynamoDB adapter submits version conditions with its transaction. SQLite holds an immediate write transaction while checking and applying the same state changes. [Booking domain](../lablock/domain.py) · [Audit commit](../lablock/audit.py) · [Storage adapters](../lablock/store.py)

Transactions can conflict and the application re-evaluates against current records. The DynamoDB SDK submission includes an idempotency token for its transaction. API requests can still lose the result after a successful commit, so the UI should direct the user to their booking or approval records before retrying an unverified operation. There is no end-to-end exactly-once guarantee across distinct HTTP requests. [Gateway response handling](../agent/gateway.py)

## Evidence and observability

Policy Trace displays recorded stages, enforcement mechanisms, outcomes, timestamps and durations. Actual tool receipts determine confirmations. CloudWatch supplements application audit records when the log configuration is deployed. The UI should distinguish an observed denial from an unverified operation and display an audit ID only when available. [Audit record shape](../lablock/audit.py) · [Policy reference](security-policies.md)
