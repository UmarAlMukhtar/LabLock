"use client";

import { type FormEvent, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useSession } from "@/components/Session";
import { request, type Receipt } from "@/lib/api";
import { Badge, Empty, Panel, Trace, when, windowText, type AuditRow, type Policy, type RecordRow } from "./parts";
import { PolicyLab } from "./policy-lab";
import "./security.css";

type Overview = { equipment: RecordRow[]; users: number; bookings: number; approvals: number; audit_events: number; denials: number; health: string };
const supervisorTabs = ["Approval queue", "Supervised bookings", "Training records"];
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
  const tabs = isAdmin ? adminTabs : supervisorTabs;
  const current = tab && tabs.includes(tab) ? tab : tabs[0];

  if (loading) return <div className="page-wrap security-shell"><p role="status">Checking access…</p></div>;
  if (!role || (role !== "admin" && role !== "supervisor")) {
    return <div className="page-wrap security-shell">
      <h1>Staff access required</h1>
      {sessionError && <p role="alert">{sessionError}</p>}
      <div className="security-actions"><Link className="button button-primary" href={role ? "/workspace" : "/login"}>{role ? "Open workspace" : "Sign in"}</Link></div>
    </div>;
  }

  return <div className="page-wrap security-shell">
    <h1>{isAdmin ? "Security console" : "Supervise lab access"}</h1>
    <nav className="security-tabs" aria-label="Security console sections">
      {tabs.map((name) => <button className="security-tab" type="button" aria-pressed={current === name} key={name} onClick={() => setTab(name)}>{name}</button>)}
    </nav>
    <div className="view-enter" key={`${session?.user?.id}:${current}`}>
      <SecuritySection section={current} />
    </div>
  </div>;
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
  const rows = queue
    ? data?.rows.slice().sort((a, b) => Number(b.status === "pending") - Number(a.status === "pending"))
    : data?.rows;
  return <Panel title={section}>
    <ReadState {...state} />
    {action.feedback}
    {data?.rows.length === 0 && <Empty>No records in your equipment scope.</Empty>}
    <div className="security-list">
      {rows?.map((row) => {
        const expired = queue && row.status === "approved" && row.expires_at
          && Date.parse(row.expires_at) <= fetchedAt;
        const status = expired ? "expired" : row.status;
        return <article className="security-row" key={row.id}>
          <div className="security-flex">
            <h3>{row.student_name || row.user_id || row.name || row.id}</h3>
            {status && <Badge state={status} />}
          </div>
          <p>{training ? row.training : row.equipment_id}</p>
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
  return <Panel title="Policy registry">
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
    return `${row.id} ${row.actor_id} ${row.tool} ${row.tool.replaceAll("_", " ")} ${row.code} ${policies}`.toLowerCase().includes(query);
  });
  const blocked = rows.filter((row) => !row.ok);
  const violations = Object.entries(blocked.reduce<Record<string, number>>((counts, row) => {
    counts[row.code] = (counts[row.code] || 0) + 1;
    return counts;
  }, {})).sort((a, b) => b[1] - a[1]);

  return <>
    <Panel title="Audit activity">
      <ReadState {...state} />
      {state.data && <dl className="security-scores">
        <Stat label="Events" value={rows.length} />
        <Stat label="Allowed" value={rows.length - blocked.length} />
        <Stat label="Blocked" value={blocked.length} />
        <Stat label="Agent requests" value={rows.filter((row) => row.tool === "chat" && row.source === "api").length} />
      </dl>}
      {violations.length > 0 && <details className="security-detail">
        <summary>Blocks by policy</summary>
        <dl className="security-scores">
          {violations.map(([code, count]) => <Stat key={code} label={code} value={count} />)}
        </dl>
      </details>}
      <div className="security-form">
        <label className="security-field">Outcome
          <select value={kind} onChange={(event) => setKind(event.target.value)}>
            <option value="all">All outcomes</option><option value="allowed">Allowed</option><option value="blocked">Blocked</option>
          </select>
        </label>
        <label className="security-field">Find records
          <input type="search" placeholder="Actor, tool, policy or audit ID" value={term} onChange={(event) => setTerm(event.target.value)} />
        </label>
        <button className="security-button" onClick={state.reload}>Refresh</button>
      </div>
      {state.data && filtered.length === 0 && <Empty>No events match these filters.</Empty>}
      <div className="security-list">{filtered.map((event) => <details className="security-row" key={event.id}>
        <summary>
          <span>{event.tool.replaceAll("_", " ")}</span>
          <span className="security-subtle">{when(event.at)}</span>
          <Badge state={event.ok ? "Allowed" : "Blocked"} />
        </summary>
        <div className="security-detail">
          <p>{event.message} · {event.code}</p>
          <p>{event.actor_id} · {event.source || "Source unavailable"}</p>
          <p className="security-subtle">Audit ID <code>{event.id}</code></p>
          <Trace stages={event.trace} />
        </div>
      </details>)}</div>
    </Panel>
  </>;
}

function Stat({ label, value }: { label: string; value: string | number }) {
  return <div><dt>{label}</dt><dd>{value}</dd></div>;
}

function AdminOverview({ equipmentOnly }: { equipmentOnly: boolean }) {
  const load = useCallback(() => human<Overview>("admin_overview"), []);
  const state = useData(load);
  const action = useMutation(state.reload);
  const equipment = state.data?.equipment || [];
  const maintenance = equipment.filter((row) => row.status === "maintenance");
  if (!equipmentOnly) return <Panel title="Overview">
    <ReadState {...state} />
    {state.data && <>
      <dl className="security-scores">
        <Stat label="Equipment" value={equipment.length} />
        <Stat label="Reservations" value={state.data.bookings} />
        <Stat label="Approvals" value={state.data.approvals} />
        <Stat label="Users" value={state.data.users} />
        <Stat label="Audit events" value={state.data.audit_events} />
        <Stat label="Denials" value={state.data.denials} />
      </dl>
      <h3>Maintenance</h3>
      <ul className="security-list">
        {maintenance.map((row) => <li className="security-row" key={row.id}>{row.name || row.id}</li>)}
        {maintenance.length === 0 && <li className="security-empty">No equipment in maintenance.</li>}
      </ul>
      <p role="status">Application <Badge state={state.data.health} /></p>
    </>}
  </Panel>;

  function update(event: FormEvent<HTMLFormElement>, id: string) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    void action.run("manage_equipment", { equipment_id: id, status: data.get("status"), max_minutes: Number(data.get("max")) });
  }
  return <Panel title="Equipment">
    <ReadState {...state} />
    {action.feedback}
    {state.data && equipment.length === 0 && <Empty>No equipment is configured.</Empty>}
    <div className="security-list">{equipment.map((row) => <details className="security-row" key={row.id}>
      <summary>{row.name || row.id} {row.status && <Badge state={row.status} />}</summary>
      <form className="security-form" onSubmit={(event) => update(event, row.id)} key={`${row.status}:${row.max_minutes}`}>
        <label className="security-field">Operating status<select name="status" defaultValue={row.status}><option value="available">Available</option><option value="maintenance">Maintenance</option></select></label>
        <label className="security-field">Maximum minutes<input name="max" type="number" min={30} step={30} required defaultValue={row.max_minutes} /></label>
        <button className="security-button" type="submit" disabled={action.pending}>Save equipment</button>
      </form>
    </details>)}</div>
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
    <Panel title="Users">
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
    <Panel title="Certification">
      <form className="security-form" onSubmit={saveCertification}>
        <label className="security-field">Student<select name="user" required defaultValue=""><option value="" disabled>Select a student</option>
          {users.filter((user) => user.role === "student").map((user) => <option key={user.id} value={user.id}>{user.name || user.id}</option>)}
        </select></label>
        <label className="security-field">Training<input name="training" type="text" required maxLength={107} /></label>
        <label className="security-field">Expires on (UTC)<input name="expires" type="date" required /></label>
        <label className="security-field">Status<select name="status"><option value="valid">Valid</option><option value="revoked">Revoked</option></select></label>
        <button className="security-button" type="submit" disabled={action.pending || users.length === 0}>Save certification</button>
      </form>
    </Panel>
  </>;
}
