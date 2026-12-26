export type Item = {
  version: number;
  contact_delay: number | null;
  outbound: number;
  inferences: number;
  takeovers: number;
  id: string;
  name: string;
  awb: string;
  brand: string;
  issue: string;
  lang: string;
  attempt: number;
  amount: number;
  status: string;
  opened: number;
  updated: number;
  resolved: number | null;
  outcome: string | null;
  contacted: boolean;
  replied: boolean;
  sync_issue?: boolean;
  last: string;
};
export type Inbox = {
  cases: Item[];
  demo: boolean;
  voice?: boolean;
  telegram?: boolean;
  templates: Record<string, string>;
  warnings: string[];
};
export type Msg = { at: number; actor: string; text: string; client_id?: string };
export type VoiceCall = {
  status: 'ringing' | 'answered' | 'missed' | 'declined' | 'ended';
  expires: number;
  lang: 'en' | 'hinglish' | 'hi' | 'ta';
};
export type Chat = {
  telegram?: 'available' | 'connected' | null;
  languages?: VoiceCall['lang'][];
  call?: VoiceCall | null;
  version: number;
  messages: Msg[];
  status: string;
  choices: string[];
  lang: string;
  brand: string;
};
export type Detail = Item & {
  telegram?: Chat['telegram'];
  call?: VoiceCall | null;
  can_ring?: boolean;
  templates: Record<string, string>;
  token: string;
  messages: Msg[];
  timeline: { at: number; label: string; detail: string }[];
  dispatch_review?: boolean;
  related?: { attempt: number; status: string; timeline: Detail['timeline'] }[];
  proposal: { action: string; payload: Record<string, string> } | null;
  operations: {
    attempts: number;
    action: string;
    status: string;
    confirmed_at?: number;
    receipt?: string;
    booking?: { date: string; slot: string };
  }[];
};
export const reasons: Record<string, string> = {
  CUSTOMER_NOT_REACHABLE: 'Customer unreachable',
  ADDRESS_ISSUE: 'Address issue',
  COD_NOT_READY: 'Cash unavailable',
  FUTURE_DELIVERY_REQUESTED: 'Reschedule delivery',
  CUSTOMER_REFUSED: 'Order refused',
};
export const langs: Record<string, string> = {
  auto: 'Auto-detect',
  en: 'English',
  hinglish: 'Hinglish',
  hi: 'Hindi',
  ta: 'Tamil',
};
export const states: Record<string, string> = {
  active: 'AI active',
  human: 'Operator',
  needs_ops: 'Needs ops',
  closed: 'Closed',
  pending: 'Writing to TMS',
  stopped: 'Opted out',
  stopping: 'Opt-out pending',
  resolved: 'Resolved',
  uncertain: 'Verify update',
};
export const outcomes: Record<string, string> = {
  reattempt: 'Re-attempt',
  address_update: 'Address update',
  prepaid: 'Prepaid switch',
  rto: 'Return',
  opt_out: 'Opt-out',
};
const clock = new Intl.DateTimeFormat('en-US', {
  hour: 'numeric',
  minute: '2-digit',
  timeZone: 'Asia/Kolkata',
});
const calendar = new Intl.DateTimeFormat('en-GB', {
  day: 'numeric',
  month: 'short',
  timeZone: 'Asia/Kolkata',
});
export const fmt = (t: number) => clock.format(t * 1000);
export const day = (t: number) => calendar.format(t * 1000);
export const dateLabel = (t: number) => (day(t) === day(Date.now() / 1000) ? 'Today' : day(t));
export const needsOps = (i: Item) =>
  !!i.sync_issue || ['needs_ops', 'human', 'uncertain', 'stopping'].includes(i.status);
export const closed = (status: string) =>
  ['resolved', 'stopped', 'stopping', 'closed'].includes(status);

// The public page never borrows a private desk session when a demo is active.
export const demoToken = () => (location.pathname === '/' ? sessionStorage.getItem('demo') : null);

export class ReplyRejected extends Error {}

export async function api<T>(
  url: string,
  body?: object,
  token = demoToken() || sessionStorage.getItem('ops') || '',
  signal?: AbortSignal,
  previous?: { tag?: string; data?: T },
): Promise<T> {
  const result = await fetch('/api/' + url, {
    signal: signal
      ? AbortSignal.any([signal, AbortSignal.timeout(20000)])
      : AbortSignal.timeout(45000),
    method: body ? 'POST' : 'GET',
    headers: {
      'Content-Type': 'application/json',
      ...(previous?.tag ? { 'If-None-Match': previous.tag } : {}),
      ...(token ? { Authorization: 'Bearer ' + token } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (result.status === 304 && previous?.data !== undefined) return previous.data;
  if (result.status === 401 && url.startsWith('ops')) throw Error('login');
  if (result.status === 429) throw Error((await result.json()).detail);
  if (result.status === 409)
    throw Error('Conversation changed. Review the latest messages before sending again.');
  if (result.status === 422 && url.endsWith('/custom'))
    throw new ReplyRejected((await result.json()).detail);
  if (!result.ok)
    throw Error((await result.json().catch(() => null))?.detail || 'Service unavailable');
  const data = await result.json();
  if (previous) {
    previous.tag = result.headers.get('ETag') ?? undefined;
    previous.data = data;
  }
  return data;
}

export function currentShipments(rows: Item[]) {
  const latest = new Map<string, Item>();
  for (const row of rows) {
    if (!row.contacted) continue;
    const old = latest.get(row.awb);
    if (!old || row.opened > old.opened || (row.opened === old.opened && row.attempt > old.attempt))
      latest.set(row.awb, row);
  }
  return [...latest.values()];
}

export function metrics(rows: Item[]) {
  const cases = currentShipments(rows);
  const resolved = cases.filter(
    (i) =>
      i.resolved != null &&
      i.outcome &&
      ['reattempt', 'address_update', 'prepaid', 'rto'].includes(i.outcome),
  );
  const timed = cases.filter((i) => i.contact_delay != null && i.contact_delay >= 0);
  const durations = resolved.map((i) => (i.resolved! - i.opened) / 60).sort((a, b) => a - b);
  const n = durations.length;
  const rescued = resolved.filter((i) => i.outcome !== 'rto').length;
  return {
    cases,
    verified: resolved,
    timed: timed.length,
    onTime: timed.filter((i) => i.contact_delay! <= 1800).length,
    count: cases.length,
    resolved: n,
    rescued,
    replied: cases.filter((i) => i.replied).length,
    rate: cases.length ? (100 * rescued) / cases.length : null,
    median: n ? (durations[Math.floor((n - 1) / 2)] + durations[Math.floor(n / 2)]) / 2 : null,
  };
}

// Superseded attempts still incurred costs. Only the current verified outcome
// contributes to the denominator. Empty rates mean unknown, not free.
export function costs(history: Item[], cohort: Item[], rates: string[]) {
  const m = metrics(cohort);
  const awbs = new Set(m.cases.map((c) => c.awb));
  const work = history.filter((c) => awbs.has(c.awb));
  const sum = (k: 'outbound' | 'inferences' | 'takeovers') => work.reduce((n, c) => n + c[k], 0);
  const units = [sum('outbound'), sum('inferences'), work.length, sum('takeovers')];
  const parts = units.map((qty, i) => {
    const rate = Number(rates[i]);
    return rates[i]?.trim() && rate >= 0 && Number.isFinite(rate * qty)
      ? Math.round(qty * rate * 100) / 100
      : null;
  });
  const total = parts.some((n) => n === null) ? null : parts.reduce<number>((s, n) => s + n!, 0);
  return { units, parts, total, perRescue: m.rescued && total !== null ? total / m.rescued : null };
}
