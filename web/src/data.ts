export type Item = {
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
  last: string;
};
export type Inbox = {
  cases: Item[];
  demo: boolean;
  templates: Record<string, string>;
  warnings: string[];
};
export type Msg = { at: number; actor: string; text: string };
export type Chat = {
  messages: Msg[];
  status: string;
  choices: string[];
  lang: string;
  brand: string;
};
export type Detail = Item & {
  token: string;
  messages: Msg[];
  timeline: { at: number; label: string; detail: string }[];
  proposal: { action: string; payload: Record<string, string> } | null;
  operations: { attempts: number; action: string; status: string }[];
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
export const fmt = (t: number) =>
  new Date(t * 1000).toLocaleTimeString('en-US', {
    hour: 'numeric',
    minute: '2-digit',
    timeZone: 'Asia/Kolkata',
  });
export const day = (t: number) =>
  new Date(t * 1000).toLocaleDateString('en-GB', {
    day: 'numeric',
    month: 'short',
    timeZone: 'Asia/Kolkata',
  });
export const dateLabel = (t: number) => (day(t) === day(Date.now() / 1000) ? 'Today' : day(t));
export const needsOps = (i: Item) =>
  ['needs_ops', 'human', 'uncertain', 'stopping'].includes(i.status);
export const closed = (status: string) =>
  ['resolved', 'stopped', 'stopping', 'closed'].includes(status);

export async function api<T>(
  url: string,
  body?: object,
  token = sessionStorage.getItem('ops') || '',
): Promise<T> {
  const result = await fetch('/api/' + url, {
    method: body ? 'POST' : 'GET',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: 'Bearer ' + token } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (result.status === 401 && url.startsWith('ops')) throw Error('login');
  if (!result.ok) throw Error((await result.json()).detail || 'Service unavailable');
  return result.json();
}

export function metrics(rows: Item[]) {
  // Count each shipment once. A newer NDR supersedes an earlier provisional rescue.
  const cases = [
    ...new Map(
      rows
        .filter((i) => i.contacted)
        .sort((a, b) => a.opened - b.opened)
        .map((i) => [i.awb, i]),
    ).values(),
  ];
  const resolved = cases.filter((i) => i.resolved !== null);
  const durations = resolved.map((i) => (i.resolved! - i.opened) / 60).sort((a, b) => a - b);
  const n = durations.length;
  const rescued = resolved.filter((i) => i.outcome !== 'rto').length;
  return {
    count: cases.length,
    resolved: n,
    rescued,
    replied: cases.filter((i) => i.replied).length,
    rate: cases.length ? (100 * rescued) / cases.length : null,
    median: n ? (durations[Math.floor((n - 1) / 2)] + durations[Math.floor(n / 2)]) / 2 : null,
  };
}
