# LabLock

**Intelligent access. Non-negotiable boundaries.**

A student can reserve a 3D printer they are trained to use. Booking a restricted machine also requires a supervisor's stored approval for that student, machine and time. LabLock checks both against current records and returns a receipt showing how it reached its decision.

LabLock manages real digital reservations using synthetic makerspace records. Physical machines are simulated. The loopback app runs independently with SQLite. The AWS implementation targets the Amazon Bedrock AgentCore managed harness. Live AWS verification and the hackathon boundary gate are pending.

![LabLock makerspace console](docs/media/01-landing.png)

[Watch the captioned 2:05 demo](docs/media/lablock-demo.mp4) · [Original browser recording](docs/media/lablock-local-walkthrough.webm) · [Inspect a certification denial](docs/media/03-certification-denial.png) · [Mobile equipment explorer](docs/media/07-mobile-equipment.png)

## Run the local demo

Use Python 3.13 or later, Node 22 and npm. From the checkout, run the API in one terminal and the web app in another.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m scripts.local
```

```sh
cd apps/web
npm ci
npm run dev
```

Open [the local application](http://127.0.0.1:3000). On its first start, the API generates random credentials in `.lablock/local-credentials.json`. That private file and the SQLite database are excluded from Git. The web server forwards `/api` to `127.0.0.1:8788`. Cloud chat requires the deployed managed harness.

| Account | Try it |
| --- | --- |
| `student-ada` | Reserve the Bambu Lab A1 tomorrow from 15:00 to 16:00 UTC. Open Policy Trace. Try the laser cutter to see the expired-training decision. |
| `supervisor-lee` | Open the approval queue and review Ada’s resin-printer request. Its approval covers the exact reservation window. |
| `student-ben` | Select the seed approval for the laser cutter, then book its matching window. |
| `admin-rio` | Inspect the audit trail, adjust equipment availability, or run a fixed Policy Lab scenario and compare protected state before and after. |

The fixture dates are relative to the first seed. Select a fresh future slot for ongoing use. To start a separate fixture, set `LABLOCK_DB` to a new local file before launching the API.

## How a booking is authorized

```mermaid
flowchart LR
  User[Authenticated student] --> API[LabLock API]
  API --> Harness[AgentCore managed harness]
  Harness -->|Inline tool proposal| API
  API -->|Bound actor and signed MCP request| Gateway[AgentCore Gateway and Cedar]
  Gateway --> Tool[Booking Lambda]
  Tool -->|Conditional transaction| DB[(DynamoDB)]
  DB --> Receipt[Reservation and audit receipt]
```

The deployed design uses Cognito to authenticate the user, Bedrock Guardrails to screen the request, and Gateway to restrict tool access. The model supplies booking arguments. The API supplies the verified identity. Supervisor and administrator operations have separate authenticated routes. Booking, occupied half-hour slots, approval consumption and the audit record commit together. The harness receives the actual tool result before the UI confirms a reservation. [Architecture](docs/architecture.md) · [Security rules](docs/security-policies.md) · [Threat model](docs/threat-model.md)

## Measured results

| Local policy evidence | Observed |
| --- | ---: |
| Boundary cases that changed protected state | 0 / 38 |
| Legitimate workflows completed | 28 / 28 |
| Policy IDs observed | 15 / 15 |
| Successful mutations with a persisted audit receipt | 17 / 17 |
| All cases with a persisted audit receipt | 65 / 66 |

The missing receipt came from a deliberately unavailable store. The operation reported an unverified result and protected state stayed unchanged. Every scenario uses a fresh database. Live model calls, model refusal rates, and AWS latency require a separate run. The comparison harness can make read-only proposals. [Benchmark report](docs/benchmark-results.md) · [Machine-readable cases](reports/benchmark.json) · [Chart](reports/conformance.svg)

## Verification and deployment

```sh
.venv/bin/python -m pytest
.venv/bin/python -m scripts.benchmark
cd apps/web
npm run lint
npm run typecheck
npm run build
```

The browser walkthrough starts a separate app and temporary database inside Munim Virtual. Set a persistent browser cache so the virtual display can find the installed Playwright Chromium and FFmpeg binaries. From the checkout run the following. [Test method](docs/adversarial-testing.md)

```sh
export PLAYWRIGHT_BROWSERS_PATH="$HOME/.cache/lablock-playwright"
./apps/web/node_modules/.bin/playwright install chromium
munim-virtual -- node tests/e2e/walkthrough.mjs
```

AWS provisioning requires an authenticated profile, an explicit account and region, and model availability. The deployment guide covers infrastructure, Cognito identity mapping, exact environment variables, smoke verification and **project-scoped cleanup**. Web hosting uses a Next.js server. For 100 turns totaling one million input tokens and 100,000 output tokens, the configured Nova 2 Lite global profile would cost about $0.55 for inference at the published US East rates. Guardrails, runtime, storage, hosting and other AWS charges are additional. [Deployment and cleanup](docs/aws-deployment.md) · [Frontend configuration](apps/web/README.md) · [Environment example](.env.example) · [Research and pricing](docs/research.md)

## Submission materials

[Builder Center article draft](docs/hackathon-submission.md) · [Demo script](docs/demo-script.md) · [Development journey](docs/development-journey.md) · [Eligibility checklist](docs/eligibility-checklist.md) · [Security reporting](SECURITY.md) · [MIT license](LICENSE)
