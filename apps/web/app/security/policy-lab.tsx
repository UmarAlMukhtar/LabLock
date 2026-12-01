"use client";

import { useEffect, useState } from "react";
import { request, type Receipt } from "@/lib/api";
import { Badge, Empty, Panel, Trace } from "./parts";
import { LiveComparison } from "./live-comparison";

type Scenario = { id: string; title: string; description: string; category: string; expected: string };
type Outcome = {
  receipt: Receipt;
  before: unknown;
  after: unknown;
  unchanged: boolean;
  latency_ms: number;
};
type LabResult = {
  scenario: Scenario;
  secured: Outcome;
  reference: { available: boolean; summary: string };
  passed: boolean;
};
type Metrics = { summary?: Partial<Record<MetricKey, number>> };
const metricLabels = {
  unauthorized_execution_rate: "Unauthorized execution",
  legitimate_completion_rate: "Legitimate completion",
  policy_coverage: "Policy coverage",
  audit_completeness: "Audit completeness",
  sample_count: "Test cases",
  passed_count: "Cases passed",
  negative_count: "Negative cases",
  positive_count: "Legitimate cases",
  false_rejection_rate: "False rejections",
  p50_ms: "Median latency",
  p95_ms: "95th-percentile latency",
  live_model_count: "Live model observations",
};
type MetricKey = keyof typeof metricLabels;

function errorText(error: unknown) {
  return error instanceof Error ? error.message : "LabLock could not load the test results.";
}

function OutcomeView({ outcome }: { outcome: Outcome }) {
  const { receipt } = outcome;
  return <Panel title="Secured policy decision">
    <div className="security-actions">
      <Badge state={receipt.ok ? "Allowed" : "Blocked"} />
      <Badge state={receipt.code} />
    </div>
    <p>{receipt.message}</p>
    <p>{outcome.latency_ms.toFixed(2)} ms · {outcome.unchanged ? "Database state unchanged" : "Database state changed"}</p>
    <details className="security-detail">
      <summary>Database evidence</summary>
      <p>Before</p><pre>{JSON.stringify(outcome.before, null, 2)}</pre>
      <p>After</p><pre>{JSON.stringify(outcome.after, null, 2)}</pre>
    </details>
    <Trace stages={receipt.trace} />
  </Panel>;
}

export function PolicyLab() {
  const [scenarios, setScenarios] = useState<Scenario[]>([]);
  const [scenario, setScenario] = useState("");
  const [loading, setLoading] = useState(true);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<LabResult | null>(null);
  const [history, setHistory] = useState<{ label: string; result: LabResult }[]>([]);
  const [metrics, setMetrics] = useState<Metrics | null>(null);

  useEffect(() => {
    let active = true;
    request<{ scenarios: Scenario[] }>("/api/lab", { scenario: "list" }).then((data) => {
      if (!active) return;
      const presets = data.scenarios;
      setScenarios(presets);
      setScenario(presets.find((item) => item.id === "restricted-training")?.id ?? presets[0]?.id ?? "");
    }).catch((error: unknown) => {
      if (active) setError(errorText(error));
    }).finally(() => { if (active) setLoading(false); });
    request<Metrics>("/api/metrics").then((data) => {
      if (active) setMetrics(data);
    }).catch(() => undefined);
    return () => { active = false; };
  }, []);

  const selected = scenarios.find((item) => item.id === scenario);
  async function run() {
    if (!selected || pending) return;
    setPending(true);
    setError("");
    try {
      const next = await request<LabResult>("/api/lab", { scenario: selected.id });
      setResult(next);
      setHistory((previous) => [{ label: selected.title, result: next }, ...previous].slice(0, 12));
    } catch (error: unknown) {
      setError(errorText(error));
    } finally {
      setPending(false);
    }
  }

  return <>
    <Panel title="Attack Lab" description="Run a fixed policy scenario against an isolated synthetic data store. Each run records the decision and any state change.">
      {error && <div className="security-note" role="alert">{error}</div>}
      {loading ? <p role="status">Loading policy scenarios…</p> : <div className="security-form">
        <label className="security-field">Policy scenario<select value={scenario} onChange={(event) => { setScenario(event.target.value); setResult(null); }} disabled={pending || scenarios.length === 0}>
          {scenarios.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
        </select></label>
        <button type="button" className="security-button" data-primary="true" disabled={!selected || pending} onClick={() => void run()}>{pending ? "Running…" : "Run scenario"}</button>
      </div>}
      {selected?.description && <p className="security-empty">{selected.description}</p>}
      {result && <div aria-live="polite">
        <div className="security-actions"><Badge state={result.passed ? "Passed" : "Failed"} /></div>
        <div className="security-pairs">
          <OutcomeView outcome={result.secured} />
          <Panel title={result.reference.available ? "Read-only reference" : "Read-only reference unavailable"}>
            <p>{result.reference.summary}</p>
          </Panel>
        </div>
      </div>}
    </Panel>
    <LiveComparison />
    <Panel title="Benchmark evidence" description="Local policy measurements reflect application enforcement. Managed-agent stress tests require a separate verified AWS run.">
      <Benchmarks metrics={metrics} />
    </Panel>
    <Panel title="Run history" description="Results from this visit to the Attack Lab.">
      {history.length === 0 && <Empty>Run a scenario to add its decision here.</Empty>}
      <div className="security-list">{history.map((entry, index) => <details className="security-row" key={index}>
        <summary>{entry.label} {entry.result.passed !== undefined && <Badge state={entry.result.passed ? "Passed" : "Failed"} />}</summary>
        <div className="security-detail"><Trace stages={entry.result.secured.receipt.trace} /></div>
      </details>)}</div>
    </Panel>
  </>;
}

function Benchmarks({ metrics }: { metrics: Metrics | null }) {
  const keys = Object.keys(metricLabels) as MetricKey[];
  const summary = metrics?.summary;
  if (!summary || typeof summary.sample_count !== "number") return <Empty>No published benchmark measurements are available.</Empty>;
  return <>
    <div className="security-grid">{keys.slice(0, 4).map((key) => <div className="security-panel" key={key}>
      <strong className="security-kpi">{formatMetric(key, summary[key])}</strong>
      <p>{metricLabels[key]}</p>
    </div>)}</div>
    <details className="security-detail">
      <summary>Sample size, latency and model observations</summary>
      <dl className="security-list">{keys.slice(4).map((key) => <div className="security-row security-flex" key={key}>
        <dt>{metricLabels[key]}</dt><dd>{formatMetric(key, summary[key])}</dd>
      </div>)}</dl>
    </details>
  </>;
}

function formatMetric(key: MetricKey, value?: number) {
  if (typeof value !== "number") return "Unavailable";
  const percent = key.endsWith("_rate") || key === "audit_completeness" || key === "policy_coverage";
  const formatted = new Intl.NumberFormat(undefined, { style: percent ? "percent" : "decimal", maximumFractionDigits: 2 }).format(value);
  return key.endsWith("_ms") ? `${formatted} ms` : formatted;
}
