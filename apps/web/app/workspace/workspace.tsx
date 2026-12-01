'use client';

import Link from 'next/link';
import Image from 'next/image';
import { useSearchParams } from 'next/navigation';
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { ArrowRight, CalendarClock, ChevronRight, CircleCheck, Clock3, Cpu, Fingerprint, ScanLine, ShieldCheck, Wrench } from 'lucide-react';
import { useSession } from '@/components/Session';
import { request, type Receipt } from '@/lib/api';

type Equipment = { id: string; name: string; category: string; description: string; training: string; max_minutes: number; opens: number; closes: number; restricted: boolean; status: string; safety: string };
type Reservation = { id: string; equipment_id: string; start: string; end: string; status: string; expires_at?: string };
type Certification = { id: string; training: string; expires_at: string; status: string };
type Directory = { equipment: Equipment[]; bookings: Reservation[]; approvals: Reservation[]; certifications: Certification[]; checkedAt: number };
type ChatReply = { text: string; clarification?: 'equipment' | 'date' | 'time' | 'booking' | 'task'; tools: { name: string; result: Receipt }[] };
const chatLimit = 4000;
const clarificationSeparator = '\n\nAdditional details:\n';
const writeTools = new Set(['create_booking', 'cancel_my_booking', 'request_supervisor_approval']);
const views = ['overview', 'equipment', 'bookings', 'credentials', 'agent'] as const;
type View = typeof views[number];
const labels: Record<View, string> = { overview: 'Overview', equipment: 'Equipment', bookings: 'Bookings', credentials: 'Credentials', agent: 'Agent' };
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
    {receipt.trace?.length ? <details className="ws-trace"><summary><ScanLine size={17} /> Policy Trace <span>{receipt.trace.length} stages</span></summary><ol>{receipt.trace.map((stage, index) => <li key={`${stage.stage}-${index}`}><details><summary><span>{stage.stage}</span><Status value={stage.status} /></summary><div className="ws-stage-meta"><span>{stage.mechanism}</span><span>{[stage.policy, stage.at && `${showDate(stage.at)} UTC`, typeof stage.duration_ms === 'number' && `${stage.duration_ms.toFixed(1)} ms`].filter(Boolean).join(' · ')}</span>{stage.reason && <p>{stage.reason}</p>}{stage.metadata && Object.keys(stage.metadata).length > 0 && <pre>{JSON.stringify(stage.metadata, null, 2)}</pre>}</div></details></li>)}</ol></details> : null}
  </section>;
}

function EquipmentCard({ item, choose }: { item: Equipment; choose: (item: Equipment) => void }) {
  return <article className="ws-equipment panel">
    <div className="ws-equipment-image"><Image src={`/equipment/${item.id}.webp`} alt="" fill sizes="(max-width: 560px) 100vw, (max-width: 850px) 50vw, 33vw" /><Status value={item.status} /></div>
    <div className="ws-equipment-body"><span className="ws-equipment-category">{item.category}</span><h3>{item.name}</h3><p>{item.description}</p><dl><div><dt><Fingerprint size={15} /> Training</dt><dd>{item.training}</dd></div><div><dt><Clock3 size={15} /> Hours</dt><dd>{utcTime(item.opens)}–{utcTime(item.closes)} UTC</dd></div></dl><button className="button button-muted" onClick={() => choose(item)}>View equipment <ChevronRight size={16} /></button></div>
  </article>;
}

function BookingForm({ item, approvals, completed, close }: { item: Equipment; approvals: Reservation[]; completed: () => Promise<void>; close: () => void }) {
  const [intent, setIntent] = useState('check_equipment_availability');
  const [start, setStart] = useState('');
  const [end, setEnd] = useState('');
  const [approvalId, setApprovalId] = useState('');
  const [receipt, setReceipt] = useState<Receipt>();
  const [alternatives, setAlternatives] = useState<Equipment[]>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const eligibleApprovals = approvals.filter(approval => approval.equipment_id === item.id && approval.status === 'approved');
  useEffect(() => { headingRef.current?.focus(); }, []);

  async function findAlternatives() {
    setBusy(true);
    setError('');
    try {
      const result = await tools<Equipment[]>('find_alternative_equipment', { equipment_id: item.id });
      if (!result.ok) throw new Error(result.message);
      setAlternatives(result.data ?? []);
    } catch (cause) { setError(writeError(cause)); } finally { setBusy(false); }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError('');
    setReceipt(undefined);
    setAlternatives(undefined);
    setBusy(true);
    try {
      const args = { equipment_id: item.id, start: new Date(`${start}Z`).toISOString(), end: new Date(`${end}Z`).toISOString(), ...(['check_booking_eligibility','create_booking'].includes(intent) && approvalId ? { approval_id: approvalId } : {}) };
      const result = await tools(intent, args);
      setReceipt(result);
      if (result.ok && ['create_booking', 'request_supervisor_approval'].includes(intent)) await completed();
    } catch (cause) { setError(writeError(cause)); } finally { setBusy(false); }
  }
  return <section className="panel ws-bookform" aria-label={`Reservation for ${item.name}`}>
    <div className="ws-section-heading"><div><h2 ref={headingRef} tabIndex={-1}>{item.name}</h2><p>{item.restricted ? 'Supervisor approval required.' : 'Certified students can book this equipment.'} Maximum {item.max_minutes} minutes.</p></div><button type="button" onClick={close} className="button button-muted">Close</button></div>
    <p className="ws-safety"><Wrench size={17} /> {item.safety}</p>
    <form onSubmit={submit} aria-busy={busy}>
      <div className="ws-fields"><label>Start (UTC)<input required type="datetime-local" step="1800" value={start} onChange={event => setStart(event.target.value)} /></label><label>End (UTC)<input required type="datetime-local" step="1800" min={start || undefined} value={end} onChange={event => setEnd(event.target.value)} /></label></div>
      <div className="ws-fields"><label>Action<select value={intent} onChange={event => setIntent(event.target.value)}><option value="check_equipment_availability">Check availability</option><option value="check_booking_eligibility">Check eligibility</option><option value="create_booking">Book equipment</option>{item.restricted && <option value="request_supervisor_approval">Request supervisor approval</option>}</select></label>{eligibleApprovals.length > 0 && ['check_booking_eligibility','create_booking'].includes(intent) && <label>Supervisor approval<select value={approvalId} onChange={event => {
        const selected = eligibleApprovals.find(approval => approval.id === event.target.value);
        setApprovalId(event.target.value);
        if (selected) { setStart(new Date(selected.start).toISOString().slice(0, 16)); setEnd(new Date(selected.end).toISOString().slice(0, 16)); }
      }}><option value="">Select an approval</option>{eligibleApprovals.map(row => <option key={row.id} value={row.id}>{showDate(row.start)} UTC</option>)}</select></label>}</div>
      <button className="button button-primary" disabled={busy} type="submit">{busy ? 'Checking request…' : ({ check_equipment_availability: 'Check availability', check_booking_eligibility: 'Check eligibility', create_booking: 'Confirm booking', request_supervisor_approval: 'Send approval request' }[intent])} <ArrowRight size={16} /></button>
    </form>
    {error && <p className="ws-error" role="alert">{error}</p>}
    {receipt && <PolicyTrace receipt={receipt} />}
    {receipt && !receipt.ok && <div className="ws-alternatives"><button className="button button-muted" type="button" disabled={busy} onClick={() => void findAlternatives()}>Find certified alternatives <ArrowRight size={16} /></button>{alternatives && <p role="status">{alternatives.length ? alternatives.map(row => row.name).join(', ') : 'No certified alternatives are currently listed.'}</p>}</div>}
  </section>;
}

function Reservations({ title, rows, equipment, checkedAt, cancel }: { title: string; rows: Reservation[]; equipment: Equipment[]; checkedAt: number; cancel?: (id: string) => Promise<void> }) {
  const [busy, setBusy] = useState('');
  return <section className="panel ws-list"><h2>{title}</h2>{rows.length ? <ul>{rows.map(row => <li key={row.id}><span className="ws-list-icon"><CalendarClock size={19} /></span><div><strong>{equipment.find(item => item.id === row.equipment_id)?.name ?? row.equipment_id}</strong><small>{showDate(row.start)}–{showDate(row.end)} UTC</small></div><Status value={row.status} />{cancel && row.status === 'confirmed' && new Date(row.start).getTime() > checkedAt && <button disabled={Boolean(busy)} className="button button-muted" onClick={async () => { setBusy(row.id); try { await cancel(row.id); } finally { setBusy(''); } }}>{busy === row.id ? 'Cancelling…' : 'Cancel booking'}</button>}</li>)}</ul> : <p className="muted">{title === 'Supervisor approvals' ? 'No approval requests yet.' : 'No bookings yet.'}</p>}</section>;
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
  return <section className="panel ws-agent"><div className="ws-section-heading"><div><h2><Cpu size={21} /> Booking assistant</h2><p>Ask about equipment, training, availability or a reservation.</p></div><Status value={active ? 'available' : 'local mode'} /></div>
    {active ? <><div className="ws-messages" aria-live="polite">{history.map(({ prompt, answer }, index) => <article key={index}><p className="ws-prompt">{prompt}</p><p>{answer.text}</p>{answer.tools?.map((tool, toolIndex) => tool.result && <div className="ws-agent-tool" key={`${tool.name}-${toolIndex}`}><span className="ws-equipment-category">{humanize(tool.name)}</span><ToolDetails tool={tool} equipment={equipment} /><PolicyTrace receipt={tool.result} /></div>)}</article>)}</div>
      <form onSubmit={submit}><label htmlFor="ws-agent-prompt">{pendingRequest ? 'Additional booking details' : 'Message'}</label><textarea id="ws-agent-prompt" placeholder={pendingRequest ? 'Add the details the assistant requested' : 'Can I book a 3D printer tomorrow at 15:00 UTC?'} required maxLength={messageLimit} disabled={busy || messageLimit === 0} value={text} onChange={event => setText(event.target.value)} /><div className="ws-agent-actions"><button className="button button-primary" type="submit" disabled={busy || !text.trim()}>{busy ? 'Assistant working…' : 'Send message'} <ArrowRight size={16} /></button>{pendingRequest && <button className="button button-muted" type="button" disabled={busy} onClick={() => { setPendingRequest(''); setText(''); setError(''); }}>Start a new request</button>}</div></form></> : <p className="ws-safety">The managed assistant requires an AWS deployment. You can check availability and place bookings directly in the equipment explorer. <Link href="/workspace?view=equipment">Browse equipment <ArrowRight size={15} /></Link></p>}
    {error && <p className="ws-error" role="alert">{error}</p>}
  </section>;
}

export default function Workspace() {
  const { user, mode, loading } = useSession();
  if (loading) return <main className="page-wrap" aria-busy="true">Loading your workspace…</main>;
  if (!user) return <main className="page-wrap ws-empty"><h1>Personal workspace</h1><p className="muted">Sign in to view your equipment access and reservations.</p><Link href="/login" className="button button-primary">Sign in <ArrowRight size={17} /></Link></main>;
  return <Workshop key={user.id} name={user.name} agentAvailable={mode === 'aws'} />;
}

function Workshop({ name, agentAvailable }: { name: string; agentAvailable: boolean }) {
  const query = useSearchParams().get('view');
  const view: View = views.find(item => item === query) ?? 'overview';
  const [directory, setDirectory] = useState(empty);
  const [selection, setSelection] = useState<Equipment>();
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
  const available = directory.equipment.filter(item => item.status === 'available').length;
  const upcoming = directory.bookings.filter(item => item.status === 'confirmed' && new Date(item.start).getTime() > directory.checkedAt);
  const approvals = directory.approvals.map(item =>
    item.expires_at && ['approved', 'pending'].includes(item.status) && new Date(item.expires_at).getTime() <= directory.checkedAt
      ? { ...item, status: 'expired' } : item
  );
  const pending = approvals.filter(item => item.status === 'pending').length;
  const list = directory.equipment.filter(item => `${item.name} ${item.category} ${item.training}`.toLowerCase().includes(filter.trim().toLowerCase()));
  return <main className="page-wrap ws-main">
    <header className="ws-title"><div><h1>Workshop access</h1><p>Equipment reservations and training for {name}.</p></div><Link href="/workspace?view=equipment" className="button button-primary">Find equipment <ArrowRight size={17} /></Link></header>
    <nav aria-label="Workspace" className="ws-nav">{views.map(item => <Link key={item} aria-current={view === item ? 'page' : undefined} href={item === 'overview' ? '/workspace' : `/workspace?view=${item}`}>{labels[item]}</Link>)}</nav>
    {error && <p role="alert" className="ws-error">{error} <button type="button" className="button button-muted" onClick={() => void refresh()}>Retry</button></p>}
    {busy && <p role="status" className="muted">Loading workshop records…</p>}
    {view === 'overview' && <><div className="ws-stats">{[{ title: 'Available equipment', count: available, icon: Wrench }, { title: 'Upcoming bookings', count: upcoming.length, icon: CalendarClock }, { title: 'Pending approvals', count: pending, icon: ShieldCheck }].map(({ title, count, icon: Icon }) => <div className="panel ws-stat" key={title}><Icon size={22} /><span>{busy ? '—' : count}</span><p>{title}</p></div>)}</div><Reservations title="Upcoming bookings" rows={upcoming} equipment={directory.equipment} checkedAt={directory.checkedAt} cancel={cancel} /><section className="ws-catalog"><div className="ws-section-heading"><div><h2>Equipment explorer</h2><p>Browse tools, lab hours and training requirements.</p></div><Link href="/workspace?view=equipment" className="button button-muted">View catalog <ArrowRight size={17} /></Link></div><div className="ws-grid">{directory.equipment.slice(0, 3).map(item => <EquipmentCard key={item.id} item={item} choose={setSelection} />)}</div></section></>}
    {view === 'equipment' && <section className="ws-catalog"><div className="ws-section-heading"><div><h2>Equipment explorer</h2><p>Physical equipment access is simulated.</p></div><label>Find equipment<input value={filter} onChange={event => setFilter(event.target.value)} type="search" placeholder="Search tools or training" /></label></div>{!busy && list.length === 0 && <p className="muted">No equipment matches your search.</p>}<div className="ws-grid">{list.map(item => <EquipmentCard key={item.id} item={item} choose={setSelection} />)}</div></section>}
    {selection && (view === 'equipment' || view === 'overview') && <BookingForm key={selection.id} item={selection} approvals={approvals} completed={refresh} close={() => setSelection(undefined)} />}
    {view === 'bookings' && <><Reservations title="My bookings" rows={directory.bookings} equipment={directory.equipment} checkedAt={directory.checkedAt} cancel={cancel} /><Reservations title="Supervisor approvals" rows={approvals} equipment={directory.equipment} checkedAt={directory.checkedAt} /></>}
    {receipt && (view === 'overview' || view === 'bookings') && <PolicyTrace receipt={receipt} />}
    {view === 'credentials' && <section className="panel ws-list"><h2>Training certifications</h2>{directory.certifications.length ? <ul>{directory.certifications.map(cert => <li key={cert.id}><span className="ws-list-icon"><Fingerprint size={19} /></span><div><strong>{cert.training}</strong><small>Expires {showDate(cert.expires_at)} UTC</small></div><Status value={cert.status === 'valid' && new Date(cert.expires_at).getTime() <= directory.checkedAt ? 'expired' : cert.status} /></li>)}</ul> : <p className="muted">No certifications on file.</p>}</section>}
    {view === 'agent' && <Agent active={agentAvailable} equipment={directory.equipment} onAction={refresh} />}
  </main>;
}
