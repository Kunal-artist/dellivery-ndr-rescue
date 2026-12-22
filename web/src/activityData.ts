import { needsOps, type Item } from './data';
export const periods = [
  { label: 'Last 6 hours', seconds: 3600, count: 7 },
  { label: 'Last 24 hours', seconds: 10800, count: 9 },
  { label: 'Last 7 days', seconds: 86400, count: 8 },
  { label: 'Last 30 days', seconds: 259200, count: 11 },
];

// Prefer the shortest period that includes the latest opening or resolution.
export function initialPeriod(rows: Item[], now: number) {
  if (!rows.length) return 0;
  const latest = rows.reduce((t, r) => Math.max(t, r.opened, r.resolved ?? 0), 0);
  const i = periods.findIndex((p) => now - latest <= p.seconds * (p.count - 1));
  return i < 0 ? periods.length - 1 : i;
}

export function category(row: Item) {
  if (needsOps(row)) return 2;
  if (row.status === 'resolved') return 0;
  return ['closed', 'stopped'].includes(row.status) ? 3 : 1;
}
const shortTime = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Kolkata',
  hour: '2-digit',
  minute: '2-digit',
});
const shortDay = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Kolkata',
  day: 'numeric',
  month: 'short',
});

// Include partial first and last intervals, with boundaries aligned to IST.
export function activityBins(rows: Item[], period: number, now: number) {
  const { count, seconds } = periods[period];
  const offset = 19800;
  const start = now - seconds * (count - 1);
  const base = Math.floor((start + offset) / seconds) * seconds - offset;
  const bins = Array.from({ length: count }, (_, i) => {
    const t = base + i * seconds;
    const label = (seconds < 86400 ? shortTime : shortDay).format(t * 1000);
    return { t, label, opened: 0, resolved: 0 };
  });
  for (const row of rows) {
    for (const key of ['opened', 'resolved'] as const) {
      const t = row[key];
      if (t !== null && t >= start && t <= now) bins[Math.floor((t - base) / seconds)][key]++;
    }
  }
  return bins;
}
