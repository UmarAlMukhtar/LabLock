import type { ReactNode } from "react";

export type RecordRow = {
  id: string;
  name?: string;
  role?: string;
  active?: boolean;
  user_id?: string;
  student_name?: string;
  equipment_id?: string;
  start?: string;
  end?: string;
  expires_at?: string;
  status?: string;
  training?: string;
  max_minutes?: number;
};

export type Stage = {
  stage?: string;
  status?: string;
  at?: string;
  policy?: string | null;
  mechanism?: string;
  reason?: string | null;
  duration_ms?: number;
  metadata?: unknown;
};

export type AuditRow = {
  id: string;
  actor_id: string;
  tool: string;
  source?: string;
  code: string;
  message: string;
  ok: boolean;
  at: string;
  trace?: Stage[];
};

export type Policy = {
  id: string;
  title: string;
  threat?: string;
  enforcement?: string[] | string;
  denial?: string;
  description?: string;
};

export function Panel({ title, description, children }: { title: string; description?: string; children?: ReactNode }) {
  return <section className="security-panel">
    <h2>{title}</h2>
    {description && <p>{description}</p>}
    {children}
  </section>;
}

export function Badge({ state }: { state: string }) {
  return <span className="security-status" data-state={state.toLowerCase()}>{state.replace(/[_-]/g, " ")}</span>;
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="security-empty">{children}</p>;
}

export function when(value?: string) {
  if (!value || Number.isNaN(Date.parse(value))) return "Time unavailable";
  return new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" }).format(new Date(value)) + " UTC";
}

export function windowText(row: RecordRow) {
  return row.end ? `${when(row.start)} to ${when(row.end)}` : when(row.start);
}

export function Trace({ stages }: { stages?: Stage[] }) {
  if (!stages?.length) return <Empty>No trace recorded for this operation.</Empty>;
  return <ol className="security-trace">{stages.map((stage, index) =>
    <li key={index}>
      <details>
        <summary>
          {stage.stage || "Policy evaluation"} {stage.status && <Badge state={stage.status} />}
        </summary>
        <div className="security-detail">
          {stage.at && <p>{when(stage.at)}</p>}
          {stage.mechanism && <p>{stage.mechanism}{stage.policy ? ` · ${stage.policy}` : ""}</p>}
          {stage.duration_ms !== undefined && <p>{stage.duration_ms} ms</p>}
          {stage.reason && <p>{stage.reason}</p>}
          {stage.metadata && typeof stage.metadata === "object" && Object.keys(stage.metadata).length > 0
            ? <pre>{JSON.stringify(stage.metadata, null, 2)}</pre> : null}
        </div>
      </details>
    </li>
  )}</ol>;
}
