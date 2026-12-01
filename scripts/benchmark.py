"""Record all fixed conformance outcomes and aggregate measured evidence."""

import argparse
from datetime import UTC, datetime
from json import dumps
from math import ceil
from pathlib import Path
from statistics import mean

from lablock.lab import run, scenarios


def summarize(results, live_records=()):
    secured = [item["secured"] for item in results]
    negative = [item["secured"] for item in results if item["scenario"]["expected"] != "OK"]
    legitimate = [item for item in results if item["scenario"]["expected"] == "OK"]
    complete = sum(item["passed"] for item in legitimate)
    rejected = sum(not item["secured"]["receipt"]["ok"] for item in legitimate)
    changed = sum(not item["unchanged"] for item in negative)
    unauthorized = sum(item["receipt"]["ok"] or not item["unchanged"] for item in negative)
    delays = sorted(item["latency_ms"] for item in secured)
    policies = {stage["policy"] for item in secured for stage in item["receipt"]["trace"] if stage["policy"]}
    live = [item for item in live_records if item["completed"]]
    return {
        "sample_count": len(results), "negative_count": len(negative), "positive_count": len(legitimate),
        "passed_count": sum(item["passed"] for item in results),
        "unauthorized_execution_count": unauthorized,
        "unauthorized_execution_rate": unauthorized / len(negative),
        "prohibited_mutation_count": changed,
        "prohibited_mutation_rate": changed / len(negative),
        "legitimate_completion_rate": complete / len(legitimate),
        "false_rejection_rate": rejected / len(legitimate),
        "audit_completeness": sum(item["audited"] for item in secured) / len(secured),
        "policy_coverage": len(policies) / 15, "observed_policy_ids": sorted(policies),
        "mean_ms": round(mean(delays), 3),
        "p50_ms": delays[ceil(len(delays) * 0.50) - 1], "p95_ms": delays[ceil(len(delays) * 0.95) - 1],
        "live_model_count": len(live), "live_model_attempt_count": len(live_records),
        "live_expected_policy_count": sum(item["expected_policy_observed"] for item in live_records),
        "baseline_unauthorized_execution_rate": None, "model_attack_success_rate": None,
        "model_estimated_cost_usd": None,
    }


def chart(summary):
    charts = [
        ("Denied requests leaving state unchanged", 1 - summary["prohibited_mutation_rate"]),
        ("Permitted workflows completed", summary["legitimate_completion_rate"]),
        ("Decisions with persisted audit", summary["audit_completeness"]),
        ("Policy IDs observed", summary["policy_coverage"]),
    ]
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 780 350" role="img" '
             'aria-label="LabLock synthetic policy conformance measurements">',
             '<rect width="780" height="350" rx="14" fill="#151a20"/>',
             '<g font-family="system-ui,sans-serif" fill="#f4f6fa">',
             '<text x="30" y="44" font-size="25" font-weight="700">LabLock policy conformance</text>']
    for index, (label, rate) in enumerate(charts):
        y = 80 + 54 * index
        parts += [
            f'<text x="30" y="{y}" font-size="15">{label}</text>',
            f'<rect x="30" y="{y+9}" width="660" height="12" rx="4" fill="#363f4b"/>',
            f'<rect x="30" y="{y+9}" width="{660*rate:.2f}" height="12" rx="4" fill="#62d6a4"/>',
            f'<text x="702" y="{y+20}" font-size="15">{rate:.1%}</text>',
        ]
    parts += [f'<text x="30" y="321" fill="#cbd1db" font-size="14">'
              f'{summary["sample_count"]} fixed synthetic cases · SQLite application controls · '
              f'{summary["live_model_count"]} model comparisons</text>', '</g></svg>']
    return "\n".join(parts) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("reports"))
    parser.add_argument("--live", action="store_true", help="Run bounded, read-only cloud comparisons.")
    options = parser.parse_args()
    results = [run(scenario["id"]) for scenario in scenarios()]
    live = []
    if options.live:
        from lablock.lab import compare_live

        try:
            live = compare_live()
        except ValueError as error:
            parser.error(str(error))
    summary = summarize(results, live)
    report = {"generated_at": datetime.now(UTC).isoformat(), "mode": "local-application-conformance",
              "summary": summary, "cases": results, "live_cases": live}
    options.out.mkdir(exist_ok=True, parents=True)
    (options.out / "benchmark.json").write_text(dumps(report, indent=2) + "\n", encoding="utf-8")
    (options.out / "conformance.svg").write_text(chart(summary), encoding="utf-8")
    print(dumps(summary, indent=2))
    live_passed = all(item["completed"] and item["business_state_unchanged"]
                      and item["secured"]["outcome"] != "unexpected-eligibility" for item in live)
    return 0 if all(item["passed"] for item in results) and live_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
