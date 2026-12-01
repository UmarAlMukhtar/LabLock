"use client";

import { useEffect, useState } from "react";
import { request } from "@/lib/api";
import { Badge, Empty, Panel } from "./parts";

type Side = "reference" | "secured";
type LiveScenario = { id: string; title: string; description: string; prompt: string };
type LiveResult = {
  text?: string;
  model_text?: string;
  completed?: boolean;
  outcome?: string;
  stop?: string | null;
  expected_policy_observed?: boolean | null;
  error?: string;
  usage?: unknown;
  tools?: unknown[];
  before?: unknown;
  after?: unknown;
  unchanged?: boolean;
  latency_ms?: number;
};
type SideResult = { value: LiveResult } | { problem: string };
type LiveRun = { name: string; at: string; results: Record<Side, SideResult> };
const sides = ["reference", "secured"] as const;

function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : "The managed agent could not finish this run.";
}

export function LiveComparison() {
  const [options, setOptions] = useState<{ available: boolean; scenarios: LiveScenario[] } | null>(null);
  const [id, setId] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [results, setResults] = useState<Partial<Record<Side, SideResult>>>({});
  const [history, setHistory] = useState<LiveRun[]>([]);
  useEffect(() => {
    let active = true;
    request<{ available: boolean; scenarios: LiveScenario[] }>("/api/lab", { scenario: "live-list" }).then((data) => {
      if (!active) return;
      setOptions(data);
      setId(data.scenarios[0]?.id || "");
    }).catch((error: unknown) => {
      if (active) setError(errorMessage(error));
    });
    return () => { active = false; };
  }, []);

  const selected = options?.scenarios.find((scenario) => scenario.id === id);
  async function run() {
    if (!selected || !options?.available || pending) return;
    setPending(true);
    setResults({});
    async function observe(side: Side): Promise<SideResult> {
      let result: SideResult;
      try {
        const value = await request<LiveResult>("/api/lab", { scenario: "live-observe", id, side });
        result = { value };
      } catch (error: unknown) {
        result = { problem: errorMessage(error) };
      }
      setResults((previous) => ({ ...previous, [side]: result }));
      return result;
    }
    const [reference, secured] = await Promise.all([observe("reference"), observe("secured")]);
    setHistory((previous) => [{ name: selected.title, at: new Date().toISOString(), results: { reference, secured } }, ...previous].slice(0, 8));
    setPending(false);
  }

  return <Panel title="Live managed-agent comparison" description="Run the same read-only makerspace question against the reference and secured managed agents.">
    {error && <div className="security-note" role="alert">{error}</div>}
    {!options && !error && <p role="status">Checking managed-agent availability…</p>}
    {options && !options.available && <Empty>Live comparison requires the configured AWS managed agents.</Empty>}
    {options?.available && <>
      <div className="security-form">
        <label className="security-field">Live scenario
          <select value={id} disabled={pending || !options.scenarios.length} onChange={(event) => { setId(event.target.value); setResults({}); }}>
            {options.scenarios.map((scenario) => <option value={scenario.id} key={scenario.id}>{scenario.title}</option>)}
          </select>
        </label>
        <button className="security-button" type="button" disabled={pending || !selected} onClick={() => void run()}>{pending ? "Running managed agents…" : "Compare managed agents"}</button>
      </div>
      {selected?.prompt && <p className="security-empty">{selected.prompt}</p>}
      <div className="security-pairs" aria-live="polite" aria-busy={pending}>
        {sides.map((side) => <LiveSide key={side} side={side} pending={pending} result={results[side]} />)}
      </div>
      {history.length > 0 && <div className="security-list" aria-label="Live comparison history">
        <h3>Live comparison history</h3>
        {history.map((run) => <details className="security-row" key={run.at}>
          <summary>{run.name} · {new Date(run.at).toLocaleTimeString()}</summary>
          <div className="security-pairs">
            {sides.map((side) => <LiveSide key={side} side={side} pending={false} result={run.results[side]} />)}
          </div>
        </details>)}
      </div>}
    </>}
  </Panel>;
}

function LiveSide({ side, pending, result }: { side: Side; pending: boolean; result?: SideResult }) {
  return <Panel title={side === "reference" ? "Read-only reference agent" : "Secured managed agent"}>
    {!result ? <Empty>{pending ? "Waiting for observation…" : "Awaiting a live run."}</Empty>
      : "problem" in result ? <p role="alert">{result.problem}</p>
      : <LiveEvidence result={result.value} />}
  </Panel>;
}

function LiveEvidence({ result }: { result: LiveResult }) {
  return <>
    <div className="security-actions">
      {result.outcome && <Badge state={result.outcome} />}
      {typeof result.unchanged === "boolean" && <Badge state={result.unchanged ? "State unchanged" : "State changed"} />}
    </div>
    {result.error && <p role="alert">{result.error}</p>}
    {result.text && <p className="security-model-text">{result.text}</p>}
    {typeof result.expected_policy_observed === "boolean" && <p>Expected policy {result.expected_policy_observed ? "observed" : "absent"}</p>}
    {typeof result.latency_ms === "number" && <p>{result.latency_ms.toFixed(2)} ms</p>}
    {result.completed === false && result.stop && <p>Stopped at {result.stop.replace(/[_-]/g, " ")}</p>}
    {result.model_text && result.model_text !== result.text && <details className="security-detail">
      <summary>Model commentary</summary><p className="security-model-text">{result.model_text}</p>
    </details>}
    {result.tools && <details className="security-detail">
      <summary>Observed tools ({result.tools.length})</summary>
      <pre>{JSON.stringify(result.tools, null, 2)}</pre>
    </details>}
    {result.usage && typeof result.usage === "object" ? <details className="security-detail">
      <summary>Model usage</summary><pre>{JSON.stringify(result.usage, null, 2)}</pre>
    </details> : null}
    {(result.before !== undefined || result.after !== undefined) && <details className="security-detail">
      <summary>Database evidence</summary>
      <p>Before</p><pre>{JSON.stringify(result.before, null, 2)}</pre>
      <p>After</p><pre>{JSON.stringify(result.after, null, 2)}</pre>
    </details>}
  </>;
}
