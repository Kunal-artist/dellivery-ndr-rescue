import { useState } from 'react';
import { costs, langs, metrics, outcomes, type Item } from './data';

export function Stats({ rows }: { rows: Item[] }) {
  const { count, resolved, rate, median, cases } = metrics(rows);
  const cards = [
    ['Contacted', count, 'Contacted'],
    ['Resolved', resolved, 'Resolved'],
    ['Provisional rescue', rate === null ? '—' : rate.toFixed(1) + '%', 'Rescue %'],
    ['Median time to resolve', median === null ? '—' : Math.round(median) + ' min', 'Median'],
    [
      'Waiting for a person',
      cases.filter((i) => i.status === 'needs_ops' || i.status === 'uncertain').length,
      'Waiting',
    ],
  ] as const;
  return (
    <section className="stats" aria-label="Shipment metrics">
      {cards.map(([name, value, short]) => (
        <div key={name}>
          <div className="metric">
            <span className="long">{name}</span>
            <span className="short">{short}</span>
          </div>
          <strong>{value}</strong>
        </div>
      ))}
    </section>
  );
}

function currency(v: number | null) {
  return v === null
    ? '—'
    : '₹' + v.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}
function pct(n: number, d: number) {
  return d ? ((100 * n) / d).toFixed(1) + '%' : '—';
}
function Bar({ label, n, total }: { label: string; n: number; total: number }) {
  return (
    <div className="bar">
      <span>{label}</span>
      <progress aria-label={label} value={n} max={total || 1} />
      <b>{n}</b>
    </div>
  );
}

export function Analytics({
  rows,
  history,
  demo,
}: {
  rows: Item[];
  history: Item[];
  demo: boolean;
}) {
  const m = metrics(rows);
  const [rates, setRates] = useState(() =>
    demo ? ['0.30', '0.05', '0.20', '4.00'] : ['', '', '', ''],
  );
  const { units, parts, total, perRescue } = costs(history, rows, rates);
  return (
    <section className="analytics" aria-label="Shipment analytics">
      <div className="signals surface">
        <div>
          <h3>Provisional rescues</h3>
          <strong>
            {m.rescued} / {m.count}
          </strong>
          <small>Verified recoveries out of contacted shipments</small>
        </div>
        <div>
          <h3>Reply rate</h3>
          <strong>{pct(m.replied, m.count)}</strong>
          <small>
            {m.replied} of {m.count} shipments received a reply
          </small>
        </div>
        <div>
          <h3>30 min outreach SLA</h3>
          <strong>{pct(m.onTime, m.timed)}</strong>
          <small>
            {m.onTime} of {m.timed} contacted on time · {m.count - m.timed} without timing
          </small>
        </div>
      </div>
      <div className="breakdowns surface">
        <section>
          <h2>Confirmed outcomes</h2>
          <p>
            {m.resolved} resolved across {m.count} contacted shipments
          </p>
          {Object.entries(outcomes)
            .filter(([key]) => key !== 'opt_out')
            .map(([key, label]) => (
              <Bar
                key={key}
                label={label}
                n={m.verified.filter((i) => i.outcome === key).length}
                total={m.count}
              />
            ))}
        </section>
        <section>
          <h2>Language mix</h2>
          <p>Current language per shipment</p>
          {Object.entries(langs).map(([key, label]) => (
            <Bar
              key={key}
              label={key === 'auto' ? 'Undetected' : label}
              n={m.cases.filter((i) => i.lang === key).length}
              total={m.count}
            />
          ))}
        </section>
      </div>
      <div className="finance surface">
        <h2>Cost per provisional rescue</h2>
        <strong>{currency(perRescue)}</strong>
        {perRescue !== null && perRescue > 10 && <span className="over">Over ₹10 target</span>}
        <p>
          {demo ? 'Illustrative simulator estimates.' : 'Enter estimated unit costs in ₹.'}{' '}
          {total === null
            ? 'Missing rates or usage.'
            : !m.rescued
              ? 'No verified recoveries.'
              : currency(total) + ' across ' + m.rescued + ' rescues.'}
        </p>
        <div className="cost-line">
          <span>Source</span>
          <span>Units</span>
          <span>₹ / unit</span>
          <span>Spend</span>
        </div>
        {['Messages', 'AI calls', 'Hosting per case', 'Takeovers'].map((label, i) => (
          <div className="cost-line" key={label}>
            <label htmlFor={'rate' + i}>{label}</label>
            <span>{units[i]}</span>
            <input
              aria-label={label + ' unit cost'}
              type="number"
              step="0.01"
              min="0"
              placeholder="—"
              id={'rate' + i}
              value={rates[i]}
              onChange={(e) => setRates(rates.map((v, j) => (i === j ? e.target.value : v)))}
            />
            <b>{currency(parts[i])}</b>
          </div>
        ))}
        <p>Includes earlier attempts on these AWBs. Rates reset when you leave Analytics.</p>
      </div>
      <p className="definitions">
        Counts use the latest contacted case per AWB, then apply filters. Returns count as resolved.
        Outreach runs from failed delivery to first message. Median resolution runs from case
        opening to verification. Final delivery and RTO rates are unavailable until courier scans
        arrive.
      </p>
    </section>
  );
}
