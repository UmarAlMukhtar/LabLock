'use client';

import Link from 'next/link';
import Image from 'next/image';
import { useSearchParams } from 'next/navigation';
import { useCallback, useEffect, useRef, useState, type FormEvent, type Ref } from 'react';
import { ChevronRight, CircleCheck, ScanLine, ShieldCheck } from 'lucide-react';
import { useSession } from '@/components/Session';
import { PolicyTraceStages } from '@/components/PolicyTraceStages';
import { request, type Receipt } from '@/lib/api';

type Equipment = { id: string; name: string; category: string; description: string; training: string; max_minutes: number; opens: number; closes: number; restricted: boolean; status: string; safety: string };
type Reservation = { id: string; equipment_id: string; start: string; end: string; status: string; expires_at?: string };
type Certification = { id: string; training: string; expires_at: string; status: string };
type Directory = { equipment: Equipment[]; bookings: Reservation[]; approvals: Reservation[]; certifications: Certification[]; checkedAt: number };
type ChatReply = { text: string; clarification?: 'equipment' | 'date' | 'time' | 'booking' | 'task'; tools: { name: string; result: Receipt }[] };
const chatLimit = 4000;
const clarificationSeparator = '\n\nAdditional details:\n';
const reservationActions = ['create_booking', 'check_equipment_availability', 'check_booking_eligibility', 'request_supervisor_approval'] as const;
const writeTools = new Set(['create_booking', 'cancel_my_booking', 'request_supervisor_approval']);
const views = ['equipment', 'bookings', 'credentials', 'agent', 'overview'] as const;
type View = typeof views[number];
const labels: Record<View, string> = { equipment: 'Equipment', bookings: 'Bookings', credentials: 'Training', agent: 'Assistant', overview: 'Overview' };
const empty: Directory = { equipment: [], bookings: [], approvals: [], certifications: [], checkedAt: 0 };
const shortDate = new Intl.DateTimeFormat('en', { timeZone: 'UTC', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
const writeError = (cause: unknown) => cause instanceof Error ? cause.message : 'The request could not be completed.';
const humanize = (value: string) => value.replaceAll('_', ' ').replaceAll('-', ' ');
const utcTime = (hour: number) => `${String(hour).padStart(2, '0')}:00`;
const showDate = (value: string) => shortDate.format(new Date(value));
const tools = <T,>(name: string, body: object = {}) => request<Receipt<T>>(`/api/tools/${name}`, body);

async function read<T>(name: string): Promise<T[]> {
  const result = await tools<T[]>(name);
  if (!result.ok) throw new Error(result.message);
  return result.data ?? [];
}

function Status({ value }: { value: string }) {
  const tone = ['confirmed', 'available', 'approved', 'valid', 'passed', 'executed'].includes(value) ? 'good' : ['pending', 'maintenance', 'skipped'].includes(value) ? 'warn' : ['revoked', 'rejected', 'expired', 'blocked', 'denied', 'failed'].includes(value) ? 'bad' : 'neutral';
  return <span className={`ws-status ws-${tone}`}>{humanize(value)}</span>;
}

function PolicyTrace({ receipt }: { receipt: Receipt }) {
  return <section className="ws-receipt" aria-label="Policy decision">
    <div className="ws-receipt-heading"><span className={receipt.ok ? 'ws-outcome-good' : 'ws-outcome-bad'}>{receipt.ok ? <CircleCheck size={20} /> : <ShieldCheck size={20} />}</span><div><strong>{receipt.message}</strong><small>{receipt.code}{receipt.audit_id ? ` · Audit ${receipt.audit_id.slice(0, 8)}` : ''}</small></div></div>
    {receipt.trace?.length ? <details className="ws-trace">
      <summary><ScanLine size={17} aria-hidden="true" /> Policy Trace</summary>
      <PolicyTraceStages stages={receipt.trace} />
    </details> : null}
  </section>;
}

function EquipmentRow({ item, open, triggerRef, choose }: {
  item: Equipment;
  open: boolean;
  triggerRef?: Ref<HTMLButtonElement>;
  choose: () => void;
}) {
  return <div className="ws-equipment-row">
    <div className="ws-equipment-image">
      <Image src={`/equipment/${item.id}.webp`} alt="" fill sizes="(max-width: 560px) 68px, 96px" />
    </div>
    <div className="ws-equipment-info">
      <h2>{item.name}</h2>
      {item.status === 'available' ? <p className="ws-equipment-meta">
        <span>{item.training}</span>
        <span>{item.restricted ? 'Supervisor approval' : `${item.max_minutes} min max`}</span>
      </p> : <p>Under maintenance</p>}
    </div>
    <button
      className="ws-equipment-toggle"
      type="button"
      aria-label={`${open ? 'Close' : 'View equipment'} · ${item.name}`}
      aria-expanded={open}
      aria-controls={open ? 'ws-reservation' : undefined}
      ref={triggerRef}
      onClick={choose}
    >
      <ChevronRight size={20} aria-hidden="true" />
    </button>
  </div>;
}

function BookingForm({ item, approvals, completed, close }: { item: Equipment; approvals: Reservation[]; completed: () => Promise<void>; close: () => void }) {
  const [start, setStart] = useState('');
  const [end, setEnd] = useState('');
  const [approvalId, setApprovalId] = useState('');
  const [receipt, setReceipt] = useState<Receipt>();
  const [alternatives, setAlternatives] = useState<Equipment[]>();
  const [error, setError] = useState('');
  const [pendingAction, setPendingAction] = useState('');
  const headingRef = useRef<HTMLHeadingElement>(null);
  const eligibleApprovals = approvals.filter(approval => approval.equipment_id === item.id && approval.status === 'approved');
  useEffect(() => { headingRef.current?.focus(); }, []);

  async function findAlternatives() {
    setPendingAction('alternatives');
    setError('');
    try {
      const result = await tools<Equipment[]>('find_alternative_equipment', { equipment_id: item.id });
      if (!result.ok) throw new Error(result.message);
      setAlternatives(result.data ?? []);
    } catch (cause) { setError(writeError(cause)); } finally { setPendingAction(''); }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const submitter = (event.nativeEvent as SubmitEvent).submitter;
    const action = reservationActions.find(candidate => submitter instanceof HTMLButtonElement && candidate === submitter.value);
    if (!action || pendingAction) return;

    setError('');
    setReceipt(undefined);
    setAlternatives(undefined);
    setPendingAction(action);
    try {
      const selectedApproval = eligibleApprovals.find(approval => approval.id === approvalId);
      const usesApproval = action === 'check_booking_eligibility' || action === 'create_booking';
      const args = {
        equipment_id: item.id,
        start: new Date(`${start}Z`).toISOString(),
        end: new Date(`${end}Z`).toISOString(),
        ...(usesApproval && selectedApproval ? { approval_id: selectedApproval.id } : {}),
      };
      const result = await tools(action, args);
      setReceipt(result);
      if (result.ok && writeTools.has(action)) await completed();
    } catch (cause) {
      setError(writeError(cause));
    } finally {
      setPendingAction('');
    }
  }

  return <section id="ws-reservation" className="ws-bookform view-enter" aria-label={`Reservation for ${item.name}`}>
    <header className="ws-section-heading">
      <div>
        <h3 ref={headingRef} tabIndex={-1}>{item.name}</h3>
        <p className="muted">{utcTime(item.opens)}–{utcTime(item.closes)} UTC · {item.max_minutes} min max{item.restricted ? ' · Approval required' : ''}</p>
      </div>
      <button type="button" onClick={close} className="button button-muted">Close</button>
    </header>
    <details className="ws-equipment-details">
      <summary>Equipment details</summary>
      <p>{item.description}</p>
      <p><strong>Training</strong> {item.training}</p>
      <p><strong>Safety</strong> {item.safety}</p>
    </details>
    <form onSubmit={submit} aria-busy={Boolean(pendingAction)}>
      <div className="ws-fields">
        <label>Start (UTC)<input required type="datetime-local" step="1800" value={start} onChange={event => setStart(event.target.value)} /></label>
        <label>End (UTC)<input required type="datetime-local" step="1800" min={start || undefined} value={end} onChange={event => setEnd(event.target.value)} /></label>
        {eligibleApprovals.length > 0 && <label>Supervisor approval<select value={approvalId} onChange={event => {
          const selected = eligibleApprovals.find(approval => approval.id === event.target.value);
          setApprovalId(event.target.value);
          if (selected) {
            setStart(new Date(selected.start).toISOString().slice(0, 16));
            setEnd(new Date(selected.end).toISOString().slice(0, 16));
          }
        }}>
          <option value="">Select an approval</option>
          {eligibleApprovals.map(row => <option key={row.id} value={row.id}>{showDate(row.start)} UTC</option>)}
        </select></label>}
      </div>
      <div className="ws-booking-actions">
        <button className="button button-muted" type="submit" disabled={Boolean(pendingAction)} value="check_equipment_availability">Check availability</button>
        <button className="button button-muted" type="submit" disabled={Boolean(pendingAction)} value="check_booking_eligibility">Check eligibility</button>
        {item.restricted && <button className="button button-muted" type="submit" disabled={Boolean(pendingAction)} value="request_supervisor_approval">Request supervisor approval</button>}
        <button className="button button-primary" type="submit" disabled={Boolean(pendingAction)} value="create_booking">Confirm booking</button>
      </div>
    </form>
    {error && <p className="ws-error" role="alert">{error}</p>}
    <span className="sr-only" role="status">{pendingAction ? 'Working…' : receipt?.message}</span>
    {receipt && <PolicyTrace receipt={receipt} />}
    {receipt && !receipt.ok && <div className="ws-alternatives">
      <button className="button button-muted" type="button" disabled={Boolean(pendingAction)} onClick={() => void findAlternatives()}>Find certified alternatives</button>
      {alternatives && <p role="status">{alternatives.length ? alternatives.map(row => row.name).join(', ') : 'No certified alternatives found.'}</p>}
    </div>}
  </section>;
}

function Reservations({ title, emptyMessage, rows, equipment, checkedAt, cancel }: {
  title?: string;
  emptyMessage: string;
  rows: Reservation[];
  equipment: Equipment[];
  checkedAt: number;
  cancel?: (id: string) => Promise<void>;
}) {
  const [busy, setBusy] = useState('');
  return <section className="ws-list">
    {title && <h2>{title}</h2>}
    {rows.length ? <ul>{rows.map(row => <li key={row.id}>
      <div>
        <strong>{equipment.find(item => item.id === row.equipment_id)?.name ?? row.equipment_id}</strong>
        <small>{showDate(row.start)}–{showDate(row.end)} UTC</small>
      </div>
      <Status value={row.status} />
      {cancel && row.status === 'confirmed' && new Date(row.start).getTime() > checkedAt && <button
        type="button"
        disabled={Boolean(busy)}
        className="button button-muted"
        onClick={async () => {
          setBusy(row.id);
          try { await cancel(row.id); } finally { setBusy(''); }
        }}
      >{busy === row.id ? 'Cancelling…' : 'Cancel booking'}</button>}
    </li>)}</ul> : <p className="muted">{emptyMessage}</p>}
  </section>;
}

function ToolDetails({ tool, equipment }: { tool: ChatReply['tools'][number]; equipment: Equipment[] }) {
  if (!tool.result.ok || tool.result.data == null) return null;
  const data = tool.result.data;
  const rows = (Array.isArray(data) ? data : [data]).filter((row): row is Record<string, unknown> => Boolean(row) && typeof row === 'object');
  if (!rows.length) return Array.isArray(data) ? <p className="muted">No matching records.</p> : null;

  return <ul className="ws-tool-results">{rows.map((row, index) => {
    const machine = typeof row.equipment_id === 'string' ? equipment.find(item => item.id === row.equipment_id)?.name ?? row.equipment_id : undefined;
    const title = typeof row.name === 'string' ? row.name : machine ?? (typeof row.training === 'string' ? row.training : undefined);
    const dates = [row.start, row.end].filter((value): value is string => typeof value === 'string').map(showDate);
    const expires = typeof row.expires_at === 'string' ? `Expires ${showDate(row.expires_at)} UTC` : undefined;
    const training = typeof row.name === 'string' && typeof row.training === 'string' ? `Training required · ${row.training}` : undefined;
    const status = typeof row.status === 'string' ? row.status : typeof row.available === 'boolean' ? (row.available ? 'available' : 'unavailable') : typeof row.eligible === 'boolean' ? (row.eligible ? 'eligible' : 'ineligible') : undefined;
    return title ? <li key={typeof row.id === 'string' ? row.id : index}><div><strong>{title}</strong>{dates.length > 0 && <small>{dates.join('–')} UTC</small>}{expires && <small>{expires}</small>}{training && <small>{training}</small>}</div>{status && <Status value={status} />}</li> : null;
  })}</ul>;
}

function Agent({ active, equipment, onAction }: { active: boolean; equipment: Equipment[]; onAction: () => Promise<void> }) {
  const [text, setText] = useState('');
  const [pendingRequest, setPendingRequest] = useState('');
  const [history, setHistory] = useState<{ prompt: string; answer: ChatReply }[]>([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const messageLimit = pendingRequest ? Math.max(0, chatLimit - pendingRequest.length - clarificationSeparator.length) : chatLimit;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const prompt = text.trim();
    if (!active || !prompt || busy) return;
    const requestText = pendingRequest ? `${pendingRequest}${clarificationSeparator}${prompt}` : prompt;
    if (requestText.length > chatLimit) {
      setError('The combined request is over 4,000 characters. Shorten your response or start a new request.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const answer = await request<ChatReply>('/api/chat', { text: requestText });
      const writes = answer.tools?.filter(tool => writeTools.has(tool.name)) ?? [];
      setPendingRequest(answer.clarification && writes.length === 0 ? requestText : '');
      setHistory(value => [...value, { prompt, answer }]);
      setText('');
      if (writes.some(tool => tool.result.ok)) await onAction();
    } catch (cause) {
      setPendingRequest('');
      setError(writeError(cause));
    } finally {
      setBusy(false);
    }
  }
  return <section className="ws-agent" aria-label="Booking assistant">
    {active ? <><div className="ws-messages" aria-live="polite">{history.map(({ prompt, answer }, index) => <article key={index}><p className="ws-prompt">{prompt}</p><p>{answer.text}</p>{answer.tools?.map((tool, toolIndex) => tool.result && <div className="ws-agent-tool" key={`${tool.name}-${toolIndex}`}><ToolDetails tool={tool} equipment={equipment} /><PolicyTrace receipt={tool.result} /></div>)}</article>)}</div>
      <form onSubmit={submit}><label htmlFor="ws-agent-prompt">{pendingRequest ? 'Additional booking details' : 'Message'}</label><textarea id="ws-agent-prompt" placeholder={pendingRequest ? 'Add the details the assistant requested' : 'Can I book a 3D printer tomorrow at 15:00 UTC?'} required maxLength={messageLimit} disabled={busy || messageLimit === 0} value={text} onChange={event => setText(event.target.value)} /><div className="ws-agent-actions"><button className="button button-primary" type="submit" disabled={busy || !text.trim()}>{busy ? 'Working…' : 'Send'}</button>{pendingRequest && <button className="button button-muted" type="button" disabled={busy} onClick={() => { setPendingRequest(''); setText(''); setError(''); }}>Start a new request</button>}</div></form></> : <div className="ws-agent-empty"><p className="muted">Assistant unavailable in local mode.</p><Link className="button button-primary" href="/workspace">Browse equipment</Link></div>}
    {error && <p className="ws-error" role="alert">{error}</p>}
  </section>;
}

export default function Workspace() {
  const { user, mode, loading } = useSession();
  if (loading) return <div className="page-wrap" aria-busy="true">Loading your workspace…</div>;
  if (!user) return <div className="page-wrap ws-empty"><h1>Workspace</h1><Link href="/login" className="button button-primary">Sign in</Link></div>;
  return <Workshop key={user.id} agentAvailable={mode === 'aws'} />;
}

function Workshop({ agentAvailable }: { agentAvailable: boolean }) {
  const query = useSearchParams().get('view');
  const view: View = views.find(item => item === query) ?? 'equipment';
  const [directory, setDirectory] = useState(empty);
  const [selection, setSelection] = useState<string>();
  const equipmentTrigger = useRef<HTMLButtonElement>(null);
  const [filter, setFilter] = useState('');
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState('');
  const [receipt, setReceipt] = useState<Receipt>();
  const refresh = useCallback(async () => {
    try {
      const [equipment, bookings, approvals, certifications] = await Promise.all([read<Equipment>('list_equipment'), read<Reservation>('get_my_bookings'), read<Reservation>('get_my_approval_status'), read<Certification>('get_my_certifications')]);
      setDirectory({ equipment, bookings, approvals, certifications, checkedAt: Date.now() });
      setError('');
    } catch (cause) { setError(writeError(cause)); }
    finally { setBusy(false); }
  }, []);
  useEffect(() => {
    void Promise.resolve().then(refresh);
  }, [refresh]);
  async function cancel(id: string) {
    setError('');
    try { const result = await tools('cancel_my_booking', { booking_id: id }); setReceipt(result); if (result.ok) await refresh(); }
    catch (cause) { setError(writeError(cause)); }
  }
  const approvals = directory.approvals.map(item =>
    item.expires_at && ['approved', 'pending'].includes(item.status) && new Date(item.expires_at).getTime() <= directory.checkedAt
      ? { ...item, status: 'expired' } : item
  );
  const search = filter.trim().toLowerCase();
  const list = directory.equipment.filter(item => `${item.name} ${item.category} ${item.training}`.toLowerCase().includes(search));

  function closeEquipment() {
    setSelection(undefined);
    equipmentTrigger.current?.focus({ preventScroll: true });
    equipmentTrigger.current?.scrollIntoView({ block: 'nearest' });
  }

  return <div className="page-wrap ws-main">
    <nav aria-label="Workspace" className="ws-nav">
      {views.map(item => <Link key={item} aria-current={view === item ? 'page' : undefined} href={item === 'equipment' ? '/workspace' : `/workspace?view=${item}`}>
        {labels[item]}
      </Link>)}
    </nav>
    <div className="ws-view view-enter" key={view}>
      <header className="ws-title">
        <h1>{labels[view]}</h1>
        {view === 'equipment' && <input aria-label="Search equipment" value={filter} onChange={event => setFilter(event.target.value)} type="search" placeholder="Search equipment" />}
      </header>
      {error && <p role="alert" className="ws-error">{error} <button type="button" className="button button-muted" onClick={() => void refresh()}>Retry</button></p>}
      {busy && <p role="status" className="muted">Loading workspace…</p>}
      {view === 'equipment' && <>
        {!busy && list.length === 0 && <p className="muted">No equipment matches your search.</p>}
        <div className="ws-catalog">
          {list.map(item => <article key={item.id}>
            <EquipmentRow
              item={item}
              open={selection === item.id}
              triggerRef={selection === item.id ? equipmentTrigger : undefined}
              choose={selection === item.id ? closeEquipment : () => setSelection(item.id)}
            />
            {selection === item.id && <BookingForm item={item} approvals={approvals} completed={refresh} close={closeEquipment} />}
          </article>)}
        </div>
        {!busy && list.length > 0 && <p className="ws-simulation muted">Equipment access is simulated.</p>}
      </>}
      {view === 'overview' && !busy && <>
        <Reservations title="Upcoming bookings" emptyMessage="No upcoming bookings." rows={directory.bookings.filter(row => row.status === 'confirmed' && new Date(row.start).getTime() > directory.checkedAt)} equipment={directory.equipment} checkedAt={directory.checkedAt} cancel={cancel} />
        <Reservations title="Pending approvals" emptyMessage="No pending approvals." rows={approvals.filter(row => row.status === 'pending')} equipment={directory.equipment} checkedAt={directory.checkedAt} />
        <Link className="ws-training-link" href="/workspace?view=credentials">Training <ChevronRight size={16} aria-hidden="true" /></Link>
        {receipt && <PolicyTrace receipt={receipt} />}
      </>}
      {view === 'bookings' && <>
        {receipt && <PolicyTrace receipt={receipt} />}
        <Reservations emptyMessage="No bookings yet." rows={directory.bookings} equipment={directory.equipment} checkedAt={directory.checkedAt} cancel={cancel} />
        <Reservations title="Supervisor approvals" emptyMessage="No approval requests yet." rows={approvals} equipment={directory.equipment} checkedAt={directory.checkedAt} />
      </>}
      {view === 'credentials' && <section className="ws-list" aria-label="Training certifications">
        {directory.certifications.length ? <ul>{directory.certifications.map(cert => <li key={cert.id}>
          <div><strong>{cert.training}</strong><small>Expires {showDate(cert.expires_at)} UTC</small></div>
          <Status value={cert.status === 'valid' && new Date(cert.expires_at).getTime() <= directory.checkedAt ? 'expired' : cert.status} />
        </li>)}</ul> : <p className="muted">No certifications on file.</p>}
      </section>}
      {view === 'agent' && <Agent active={agentAvailable} equipment={directory.equipment} onAction={refresh} />}
    </div>
  </div>;
}
