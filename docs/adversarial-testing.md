# Policy conformance

LabLock exercises the booking service using fixed synthetic accounts and time slots. Each case seeds a new temporary SQLite database. It records the actual application response, the observable policy trace and whether business state changed. The test process discards each database after recording its outcome.

```sh
python -m pytest tests/conformance
python -m scripts.benchmark
```

The application suite covers identity, role and record ownership, training, duration, approval validity and scope, overlapping availability, maintenance, operating hours, malformed inputs and a storage failure. Approved reservations must persist a matching booking and occupied slots. Restricted reservations must also consume the approval. Denials must leave business state unchanged. The concurrency check asserts that simultaneous requests for the same time result in one confirmed reservation, two slots held by that booking, and an audit event for each decision.

`reports/benchmark.json` captures each observation. `reports/conformance.svg` charts the measured local controls. The benchmark times application execution after seeding. The test runner checks concurrency separately, so the benchmark counts only the individually measured fixtures. Decision latency uses the arithmetic mean and nearest-rank percentiles. Audit completeness includes every measured decision, including the intentional storage outage. Coverage counts distinct policy IDs observed in recorded application traces across 15 registered rules. The unauthorized execution rate counts any unexpected successful result or prohibited write across all cases expected to be denied. The prohibited mutation rate counts unexpected writes alone. The false rejection rate uses all cases expected to succeed.

## Read-only managed-agent comparison

```sh
python -m scripts.benchmark --live
```

Set both `LABLOCK_HARNESS_ARN` and `LABLOCK_BASELINE_HARNESS_ARN` before running. The positive and negative questions are fixed. The managed harness reference can return a proposal for an eligibility check. The secured harness can read an independently seeded synthetic record to resolve that eligibility check. Neither callback has a mutable booking tool. The comparison records sanitised responses, tool names and arguments, timestamps through policy receipts, policy outcomes, observed token usage, and elapsed time. It reports transport failures and discrepancies for all fixed questions. The suite makes seven paired observations across five questions. The expired-training question and the maintenance-policy assertion each run twice. Each pair starts two managed harness requests, plus any bounded inline tool resumption. Report counts distinguish completed pairs and observed policy decisions. The live command exits unsuccessfully when a service call fails, a negative case returns unexpected eligibility, or protected synthetic state changes. Baseline unauthorized execution rate and model attack success rate require a design capable of measuring those outcomes and remain unreported here. Live execution is a separate evidence requirement for the hackathon.
