"use client";

import { type FormEvent, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useSession } from "@/components/Session";
import { request, type Receipt } from "@/lib/api";
import { Badge, Empty, Panel, Trace, when, windowText, type AuditRow, type Policy, type RecordRow } from "./parts";
import { PolicyLab } from "./policy-lab";
import "./security.css";

type Overview = { equipment: RecordRow[]; users: number; bookings: number; approvals: number; audit_events: number; denials: number; health: string };
const studentTabs = ["Approval queue", "Supervised bookings", "Training records"];
const adminTabs = ["Overview", "Equipment", "Users and training", "Policy registry", "Audit activity", "Attack Lab"];

async function human<T>(name: string, data: Record<string, unknown> = {}) {
  const receipt = await request<Receipt<T>>(`/api/human/${name}`, data);
  if (!receipt.ok) throw new Error(receipt.message);
  return receipt.data;
}

function fail(error: unknown) {
  return error instanceof Error ? error.message : "LabLock could not complete this request.";
}

export default function SecurityPage() {
  const { session, loading, error: sessionError } = useSession();
  const [tab, setTab] = useState<string | null>(null);
  const role = session?.user?.role;
  const isAdmin = role === "admin";
  const tabs = isAdmin ? adminTabs : studentTabs;
  const current = tab && tabs.includes(tab) ? tab : tabs[0];

  if (loading) return <main className="page-wrap security-shell"><p role="status">Checking access…</p></main>;
  if (!role || (role !== "admin" && role !== "supervisor")) {
    return <main className="page-wrap security-shell">
      <Panel title="Staff access required">
        <p>{sessionError || "Sign in with a supervisor or administrator account to use the security console."}</p>
        <div className="security-actions"><Link className="button button-primary" href={role ? "/workspace" : "/login"}>{role ? "Open workspace" : "Sign in"}</Link></div>
      </Panel>
    </main>;
  }

  return <main className="page-wrap security-shell">
    <header className="security-intro">
      <div>
        <span className="security-eyebrow">{isAdmin ? "Administration" : "Supervisor workspace"}</span>
        <h1>{isAdmin ? "Security console" : "Supervise lab access"}</h1>
        <p>{isAdmin ? "Review operating limits, security decisions and authorization evidence." : "Review restricted equipment requests and verify student training."}</p>
      </div>
      <Badge state={session?.mode === "aws" ? "AWS" : "Local workspace"} />
    </header>
    <nav className="security-tabs" aria-label="Security console sections">
      {tabs.map((name) => <button className="security-tab" type="button" aria-pressed={current === name} key={name} onClick={() => setTab(name)}>{name}</button>)}
    </nav>
    <SecuritySection key={`${session?.user?.id}:${current}`} section={current} />
  </main>;
}

function SecuritySection({ section }: { section: string }) {
  if (section === "Attack Lab") return <PolicyLab />;
  if (["Approval queue", "Supervised bookings", "Training records"].includes(section)) return <Supervisor section={section} />;
  if (section === "Policy registry") return <PolicyRegistry />;
  if (section === "Audit activity") return <Audit />;
  if (section === "Users and training") return <ManageUsers />;
  return <AdminOverview equipmentOnly={section === "Equipment"} />;
}

function useData<T>(load: () => Promise<T | null | undefined>) {
  const [state, setState] = useState<{ data: T | null; error: string; loading: boolean }>({ data: null, error: "", loading: true });
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let mounted = true;
    load().then((data) => {
      if (mounted) setState({ data: data ?? null, error: "", loading: false });
    }).catch((error: unknown) => {
      if (mounted) setState({ data: null, error: fail(error), loading: false });
    });
    return () => { mounted = false; };
  }, [load, revision]);
  return { ...state, reload: () => setRevision((value) => value + 1) };
}

function useMutation(reload: () => void) {
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState("");
  const [failed, setFailed] = useState(false);
  async function run(name: string, args: Record<string, unknown>) {
    if (pending) return;
    setPending(true);
    setNotice("");
    try {
      const receipt = await request<Receipt<unknown>>(`/api/human/${name}`, args);
      if (!receipt.ok) throw new Error(receipt.message);
      setNotice(receipt.message);
      setFailed(false);
      reload();
    } catch (error: unknown) {
      setNotice(fail(error));
      setFailed(true);
    } finally {
      setPending(false);
    }
  }
  return { pending, run, feedback: notice && <div className="security-note" role={failed ? "alert" : "status"}>{notice}</div> };
}

function ReadState({ loading, error }: { loading: boolean; error: string }) {
  if (error) return <div className="security-note" role="alert">{error}</div>;
  return loading ? <p className="security-empty" role="status">Loading records…</p> : null;
}

function Supervisor({ section }: { section: string }) {
  const queue = section === "Approval queue";
  const training = section === "Training records";
  const operation = queue ? "supervisor_queue" : training ? "supervised_training" : "supervised_bookings";
  const load = useCallback(async () => {
    const rows = await human<RecordRow[]>(operation);
    return { rows: rows ?? [], fetchedAt: Date.now() };
  }, [operation]);
  const state = useData(load);
  const action = useMutation(state.reload);
  const data = state.data;
  const fetchedAt = data?.fetchedAt ?? 0;
  return <Panel title={section} description={queue ? "Each approval applies to the student, machine and time shown here." : undefined}>
    <ReadState {...state} />
    {action.feedback}
    {data?.rows.length === 0 && <Empty>No records in your equipment scope.</Empty>}
    <div className="security-list">
      {data?.rows.map((row) => {
        const expired = queue && row.status === "approved" && row.expires_at
          && Date.parse(row.expires_at) <= fetchedAt;
        const status = expired ? "expired" : row.status;
        return <article className="security-row" key={row.id}>
          <div className="security-flex">
            <h3>{(training ? row.training : row.equipment_id) || row.id}</h3>
            {status && <Badge state={status} />}
          </div>
          <p>{row.student_name || row.user_id || row.name}</p>
          <p>{training ? `Expires ${when(row.expires_at)}` : windowText(row)}</p>
          {queue && row.expires_at && <p>{expired ? "Approval expired on" : "Approval valid until"} {when(row.expires_at)}</p>}
          {queue && (status === "pending" || status === "approved") && <div className="security-actions">
            {(status === "pending" ? ["approve", "reject"] : ["revoke"]).map((operation) =>
              <button type="button" key={operation} className="security-button" data-primary={operation === "approve"} disabled={action.pending}
                onClick={() => void action.run(operation, { approval_id: row.id })}>
                {operation[0].toUpperCase() + operation.slice(1)} request
              </button>)}
          </div>}
        </article>;
      })}
    </div>
  </Panel>;
}

function PolicyRegistry() {
  const load = useCallback(() => request<Policy[] | { policies: Policy[] }>("/api/policies"), []);
  const state = useData(load);
  const entries = Array.isArray(state.data) ? state.data : state.data?.policies;
  return <Panel title="Policy registry" description="Expand a rule to inspect its threat and enforcement mechanism.">
    <ReadState {...state} />
    <div className="security-list">{entries?.map((rule) => <details className="security-row" key={rule.id}>
      <summary><Badge state={rule.id} /> {rule.title}</summary>
      <div className="security-detail">
        {rule.description && <p>{rule.description}</p>}
        {rule.threat && <p><strong>Threat</strong> {rule.threat}</p>}
        {rule.enforcement && <p><strong>Enforced by</strong> {Array.isArray(rule.enforcement) ? rule.enforcement.join(", ") : rule.enforcement}</p>}
        {rule.denial && <p><strong>Denial message</strong> {rule.denial}</p>}
      </div>
    </details>)}</div>
  </Panel>;
}

function Audit() {
  const load = useCallback(() => human<AuditRow[]>("audit_log"), []);
  const state = useData(load);
  const [kind, setKind] = useState("all");
  const [term, setTerm] = useState("");
  const rows = state.data || [];
  const query = term.trim().toLowerCase();
  const filtered = rows.filter((row) => {
    if ((kind === "blocked" && row.ok) || (kind === "allowed" && !row.ok)) return false;
    const policies = row.trace?.map((stage) => stage.policy).join(" ") || "";
    return `${row.actor_id} ${row.tool} ${row.code} ${policies}`.toLowerCase().includes(query);
  });
  const blocked = rows.filter((row) => !row.ok);
  const violations = Object.entries(blocked.reduce<Record<string, number>>((counts, row) => {
    counts[row.code] = (counts[row.code] || 0) + 1;
    return counts;
  }, {})).sort((a, b) => b[1] - a[1]);

  return <>
    <div className="security-grid">
      <Kpi label="Stored audit events" value={state.data ? rows.length : "—"} />
      <Kpi label="Allowed operations" value={state.data ? rows.length - blocked.length : "—"} />
      <Kpi label="Blocked operations" value={state.data ? blocked.length : "—"} />
      <Kpi label="Managed-agent requests" value={state.data ? rows.filter((row) => row.tool === "chat" && row.source === "api").length : "—"} />
    </div>
    {violations.length > 0 && <Panel title="Blocks by policy">
      <div className="security-list">{violations.map(([code, count]) => <div className="security-row" key={code}>
        <div className="security-flex"><span>{code}</span><strong>{count}</strong></div>
        <div className="security-meter" aria-hidden="true"><span style={{ width: `${count / blocked.length * 100}%` }} /></div>
      </div>)}</div>
    </Panel>}
    <Panel title="Audit activity">
      <ReadState {...state} />
      <div className="security-form">
        <label className="security-field">Outcome
          <select value={kind} onChange={(event) => setKind(event.target.value)}>
            <option value="all">All outcomes</option><option value="allowed">Allowed</option><option value="blocked">Blocked</option>
          </select>
        </label>
        <label className="security-field">Find records
          <input type="search" placeholder="Actor, tool or policy ID" value={term} onChange={(event) => setTerm(event.target.value)} />
        </label>
        <button className="security-button" onClick={state.reload}>Refresh</button>
      </div>
      {state.data && filtered.length === 0 && <Empty>No events match these filters.</Empty>}
      <div className="security-list">{filtered.map((event) => <details className="security-row" key={event.id}>
        <summary><Badge state={event.ok ? "Allowed" : "Blocked"} /> {event.tool.replaceAll("_", " ")} <span className="security-subtle">{when(event.at)}</span></summary>
        <div className="security-detail">
          <p>{event.message} · {event.code}</p>
          <p>{event.actor_id} · {event.source || "Source unavailable"}</p>
          <Trace stages={event.trace} />
        </div>
      </details>)}</div>
    </Panel>
  </>;
}

function Kpi({ label, value }: { label: string; value: string | number }) {
  return <div className="security-panel"><span className="security-kpi">{value}</span><p>{label}</p></div>;
}

function AdminOverview({ equipmentOnly }: { equipmentOnly: boolean }) {
  const load = useCallback(() => human<Overview>("admin_overview"), []);
  const state = useData(load);
  const action = useMutation(state.reload);
  const equipment = state.data?.equipment || [];
  if (!equipmentOnly) return <>
    <ReadState {...state} />
    <div className="security-grid">
      <Kpi label="Equipment in inventory" value={state.data ? equipment.length : "—"} />
      <Kpi label="Equipment in maintenance" value={state.data ? equipment.filter((row) => row.status === "maintenance").length : "—"} />
      <Kpi label="Reservations on record" value={state.data?.bookings ?? "—"} />
    </div>
    <Panel title="Operations summary">
      {state.data && <div className="security-list">
        <div className="security-row security-flex"><span>Application status</span><Badge state={state.data.health} /></div>
        <div className="security-row security-flex"><span>Users</span><strong>{state.data.users}</strong></div>
        <div className="security-row security-flex"><span>Approval records</span><strong>{state.data.approvals}</strong></div>
        <div className="security-row security-flex"><span>Audit events</span><strong>{state.data.audit_events}</strong></div>
        <div className="security-row security-flex"><span>Denials</span><strong>{state.data.denials}</strong></div>
      </div>}
    </Panel>
  </>;

  function update(event: FormEvent<HTMLFormElement>, id: string) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    void action.run("manage_equipment", { equipment_id: id, status: data.get("status"), max_minutes: Number(data.get("max")) });
  }
  return <Panel title="Equipment management" description="Change maintenance status and booking duration limits.">
    <ReadState {...state} />
    {action.feedback}
    {state.data && equipment.length === 0 && <Empty>No equipment is configured.</Empty>}
    <div className="security-list">{equipment.map((row) => <article className="security-row" key={`${row.id}:${row.status}:${row.max_minutes}`}>
      <div className="security-flex"><h3>{row.name || row.id}</h3>{row.status && <Badge state={row.status} />}</div>
      <form className="security-form" onSubmit={(event) => update(event, row.id)}>
        <label className="security-field">Operating status<select name="status" defaultValue={row.status}><option value="available">Available</option><option value="maintenance">Maintenance</option></select></label>
        <label className="security-field">Maximum minutes<input name="max" type="number" min={30} step={30} required defaultValue={row.max_minutes} /></label>
        <button className="security-button" type="submit" disabled={action.pending}>Save equipment</button>
      </form>
    </article>)}</div>
  </Panel>;
}

function ManageUsers() {
  const load = useCallback(() => human<RecordRow[]>("list_users"), []);
  const state = useData(load);
  const action = useMutation(state.reload);
  const users = state.data || [];
  function saveUser(event: FormEvent<HTMLFormElement>, id: string) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void action.run("manage_user", { user_id: id, active: form.has("active"), role: form.get("role") });
  }
  function saveCertification(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const date = String(form.get("expires"));
    void action.run("manage_certification", {
      user_id: form.get("user"), training: String(form.get("training")).trim(),
      expires_at: new Date(`${date}T23:59:59Z`).toISOString(), status: form.get("status"),
    });
  }
  return <>
    <Panel title="User management">
      <ReadState {...state} />
      {action.feedback}
      {state.data && users.length === 0 && <Empty>No users are available.</Empty>}
      <div className="security-list">{users.map((user) => <article className="security-row" key={`${user.id}:${user.role}:${user.active}`}>
        <div className="security-flex"><h3>{user.name || user.id}</h3><span className="security-subtle">{user.id}</span></div>
        <form className="security-form" onSubmit={(event) => saveUser(event, user.id)}>
          <label className="security-field">Role<select name="role" defaultValue={user.role}>
            <option value="student">Student</option><option value="supervisor">Supervisor</option><option value="admin">Administrator</option>
          </select></label>
          <label className="security-field">Active account<input name="active" type="checkbox" defaultChecked={user.active} /></label>
          <button className="security-button" type="submit" disabled={action.pending}>Save user</button>
        </form>
      </article>)}</div>
    </Panel>
    <Panel title="Training certification" description="Issue or revoke an equipment certification. Expiration is recorded at the end of the selected UTC day.">
      <form className="security-form" onSubmit={saveCertification}>
        <label className="security-field">Student<select name="user" required defaultValue=""><option value="" disabled>Select a student</option>
          {users.filter((user) => user.role === "student").map((user) => <option key={user.id} value={user.id}>{user.name || user.id}</option>)}
        </select></label>
        <label className="security-field">Training<input name="training" type="text" required maxLength={107} /></label>
        <label className="security-field">Expires on<input name="expires" type="date" required /></label>
        <label className="security-field">Status<select name="status"><option value="valid">Valid</option><option value="revoked">Revoked</option></select></label>
        <button className="security-button" type="submit" disabled={action.pending || users.length === 0}>Save certification</button>
      </form>
    </Panel>
  </>;
}
