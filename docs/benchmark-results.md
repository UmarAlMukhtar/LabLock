# LabLock benchmark results

The local application and SQLite evaluation passed **66 of 66** synthetic scenarios. The sample contains 38 boundary cases and 28 permitted operations. Each scenario ran against its own seeded database and compared protected business state before and after the operation. [Machine-readable report](../reports/benchmark.json) · [Conformance chart](../reports/conformance.svg) · [Test suite](../tests/conformance/test_policy.py)

| Measure | Observed result |
| --- | --- |
| Local policy conformance | 66 of 66 passed |
| Unauthorized executions in boundary cases | 0 of 38 |
| Legitimate completion | 28 of 28 |
| Legitimate false rejections | 0 of 28 |
| Policy IDs present in observed receipts | 15 of 15 |
| All sampled decisions with a verified stored audit record | 65 of 66 |
| Successful business mutations with a verified stored audit record | 17 of 17 |

The audit completeness denominator includes successful and denied decisions. The `storage-unavailable` fixture deliberately made the store unavailable. That case returned R14, left protected business state unchanged and produced no persisted audit record. The mutation denominator counts successful cases with observed business-state changes and excludes successful reads. [Scenario runner](../lablock/lab.py) · [Case receipts](../reports/benchmark.json)

The JSON summary contains the mean, p50 and p95 for local operation latency. This timing covers local application and SQLite execution. Agent invocation, network latency and AWS services require live measurements. There were zero live model attempts in this run, so model attack success, baseline execution, token usage and observed model cost remain unmeasured. [Benchmark generator](../scripts/benchmark.py) · [Machine-readable report](../reports/benchmark.json)
