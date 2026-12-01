import type { TraceStage } from "@/lib/api";
import "./policy-trace-stages.css";

const utc = new Intl.DateTimeFormat("en-GB", {
  dateStyle: "medium",
  timeStyle: "short",
  timeZone: "UTC",
});

export function PolicyTraceStages({ stages }: { stages?: readonly Partial<TraceStage>[] }) {
  if (!stages?.length) return <p className="muted">No trace recorded.</p>;

  return <ol className="policy-trace-stages">
    {stages.map(({ stage, status, mechanism, policy, at, duration_ms, reason, metadata }, index) => {
      const timestamp = at ? Date.parse(at) : NaN;
      const facts = [
        mechanism,
        policy,
        Number.isFinite(timestamp) && `${utc.format(timestamp)} UTC`,
        typeof duration_ms === "number" && `${duration_ms} ms`,
      ].filter(Boolean);

      return <li key={index}>
        <details>
          <summary>
            <span>{stage || "Policy evaluation"}</span>
            {status && <span className="policy-trace-status" data-status={status.toLowerCase()}>{status.replace(/[_-]/g, " ")}</span>}
          </summary>
          <div className="policy-trace-facts">
            {facts.length > 0 && <p>{facts.join(" · ")}</p>}
            {reason && <p>{reason}</p>}
            {metadata && typeof metadata === "object" && Object.keys(metadata).length > 0 && <pre>{JSON.stringify(metadata, null, 2)}</pre>}
          </div>
        </details>
      </li>;
    })}
  </ol>;
}
