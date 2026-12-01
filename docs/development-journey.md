# LabLock development journey

The project began with the AWS Builder Center boundary gate. The event accepts the AgentCore managed harness and requires evidence from a working agent, a documented rule set, and an adversarial stress test. LabLock focuses on one job: equipment reservations in a university makerspace. [Research and event sources](research.md)

## From model output to a verified reservation

The managed harness proposes actions using an explicit student tool inventory. LabLock's backend takes the actor from authentication, checks tool arguments, and submits the call to AgentCore Gateway. The deployed design places an enforced Cedar policy on the Gateway. The tool service validates training, approval scope, hours, and availability. It writes the reservation, slot ownership, approval consumption, and audit together. The same authorization service runs against SQLite for local development and DynamoDB for AWS. [Architecture](architecture.md)

## What changed during development

| Finding | Fix |
| --- | --- |
| Training could pass the validity check while expiring before the reservation ended. | Require training to remain valid through the reservation's end. Apply the same eligibility rule to timed equipment recommendations. |
| Different denial codes for missing and foreign approval IDs disclosed whether a record existed. | Use the same code and message for both. Scope denials for existing approvals are visible to their owners. |
| The first runtime session ID used a 32-character UUID string. The SDK requires at least 33 characters. | Use the 36-character UUID representation. |
| Installed AWS CLI 2.41.0 lacked the harness data-plane invoke operation. | Pin the Python SDK whose service models expose both harness creation and invocation. |

The first two findings were caught during review of the local authorization path. The AWS findings came from tool and service model inspection. [Security policy map](security-policies.md) · [SDK and environment](research.md#sdk-and-environment)

## Evidence and limits

All 66 local scenarios matched their expected outcomes. None of the 38 negative cases produced an unauthorized state change and all 28 legitimate workflows completed. The simulated storage outage denied the action and was the only case without a persisted audit receipt. The checks exercise real SQLite transactions against synthetic data, including approval reuse, overlapping reservations, and audit persistence. The prompt-only reference is read-only. Live managed-harness calls, model response consistency, Gateway decisions, and DynamoDB behavior require an authenticated AWS run. [Machine-readable results](../reports/benchmark.json)
