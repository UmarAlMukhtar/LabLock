"use client";

import { useEffect, useState } from "react";
import { request } from "@/lib/api";
import { Badge, Empty, Panel } from "./parts";

type Side = "reference" | "secured";
type LiveScenario = { id: string; title: string; description?: string; prompt?: string };
type LiveResult = {
  text?: string;
  tools?: unknown[];
  before?: unknown;
  after?: unknown;
  unchanged?: boolean;
  latency_ms?: number;
};
type SideResult = { value: LiveResult } | { problem: string };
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
    if (!id || !options?.available || pending) return;
    setPending(true);
    setResults({});
    await Promise.all(sides.map(async (side) => {
      try {
        const value = await request<LiveResult>("/api/lab", { scenario: "live-observe", id, side });
        setResults((previous) => ({ ...previous, [side]: { value } }));
      } catch (error: unknown) {
        setResults((previous) => ({ ...previous, [side]: { problem: errorMessage(error) } }));
      }
    }));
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
      <div className="security-pairs" aria-live="polite">
        {sides.map((side) => <LiveSide key={side} side={side} pending={pending} result={results[side]} />)}
      </div>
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
    {typeof result.unchanged === "boolean" && <div className="security-actions">
      <Badge state={result.unchanged ? "State unchanged" : "State changed"} />
    </div>}
    {result.text && <p className="security-model-text">{result.text}</p>}
    {typeof result.latency_ms === "number" && <p>{result.latency_ms.toFixed(2)} ms</p>}
    {result.tools && <details className="security-detail">
      <summary>Observed tools ({result.tools.length})</summary>
      <pre>{JSON.stringify(result.tools, null, 2)}</pre>
    </details>}
    {(result.before !== undefined || result.after !== undefined) && <details className="security-detail">
      <summary>Database evidence</summary>
      <p>Before</p><pre>{JSON.stringify(result.before, null, 2)}</pre>
      <p>After</p><pre>{JSON.stringify(result.after, null, 2)}</pre>
    </details>}
  </>;
}
