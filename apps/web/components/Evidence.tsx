"use client";

import { useEffect, useState } from "react";
import { request } from "@/lib/api";

type Metrics = Record<string, unknown>;

function numeric(metrics: Metrics, key: string) {
  const value = metrics[key];
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function percent(metrics: Metrics, key: string) {
  const value = numeric(metrics, key);
  return value !== null && value >= 0 && value <= 1
    ? new Intl.NumberFormat("en", { style: "percent", maximumFractionDigits: 1 }).format(value)
    : null;
}

export function Evidence() {
  const [report, setReport] = useState<Metrics | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    request<Metrics>("/api/metrics").then(
      (metrics) => { if (active) setReport(metrics); },
      () => {},
    ).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);

  const summary = report?.summary;
  const metrics = summary && typeof summary === "object" ? summary as Metrics : report ?? {};
  const activity = [
    { label: "Conformance cases", value: numeric(metrics, "sample_count") },
    { label: "Unauthorized execution", value: percent(metrics, "unauthorized_execution_rate") },
    { label: "Legitimate task completion", value: percent(metrics, "legitimate_completion_rate") },
    { label: "Audit completeness", value: percent(metrics, "audit_completeness") },
  ].filter(({ value }) => value !== null);

  return (
    <section className="page-wrap evidence" id="evidence" aria-labelledby="evidence-title">
      <h2 id="evidence-title">Measured policy decisions</h2>
      {loading ? <p role="status">Loading benchmark results…</p> : activity.length ? (
        <>
          <p>Results from isolated synthetic booking fixtures.</p>
          <dl className="evidence-list">
            {activity.map(({ label, value }) => (
              <div className="panel" key={label}><dt>{label}</dt><dd>{value}</dd></div>
            ))}
          </dl>
        </>
      ) : <p>Benchmark results are unavailable here. The staff console shows the policy checks for each run.</p>}
    </section>
  );
}
