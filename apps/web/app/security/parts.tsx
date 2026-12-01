import type { ReactNode } from "react";
import type { TraceStage } from "@/lib/api";

export { PolicyTraceStages as Trace } from "@/components/PolicyTraceStages";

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

export type AuditRow = {
  id: string;
  actor_id: string;
  tool: string;
  source?: string;
  code: string;
  message: string;
  ok: boolean;
  at: string;
  trace?: Partial<TraceStage>[];
};

export type Policy = {
  id: string;
  title: string;
  threat?: string;
  enforcement?: string[] | string;
  denial?: string;
  description?: string;
};

export function Panel({ title, children }: { title: string; children?: ReactNode }) {
  return <section className="security-panel">
    <h2>{title}</h2>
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
