import { CircleCheck, Clock3, Phone, Target } from 'lucide-react';
import { useState } from 'react';
import { costs, langs, metrics, outcomes, type Item } from './data';

function Spark({ values, color, id }: { values: number[]; color: string; id: number }) {
  const max = Math.max(1, ...values);
  const points = values.map((v, i) => [i * 18, 34 - (v * 30) / max]);
  let path = 'M' + points[0].join(',');
  points.slice(1).forEach(([x, y], i) => {
    path += ' C' + (x - 9) + ',' + points[i][1] + ' ' + (x - 9) + ',' + y + ' ' + x + ',' + y;
  });
  return (
    <svg viewBox="0 0 126 36" className="spark" aria-hidden="true">
      <defs>
        <linearGradient id={'c' + id} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={color} stopOpacity=".18" />
          <stop offset="100%" stopColor={color} stopOpacity=".04" />
        </linearGradient>
      </defs>
      <path d={path + ' L126,36 H0 Z'} fill={'url(#c' + id + ')'} />
      <path d={path} fill="none" stroke={color} strokeWidth="1.9" />
    </svg>
  );
}
export function Stats({ rows }: { rows: Item[] }) {
  const { count, resolved, rate, median, cases } = metrics(rows);
  const sorted = [...cases].sort((a, b) => a.opened - b.opened);
  const trends = Array.from({ length: 8 }, (_, i) =>
    metrics(sorted.slice(0, Math.ceil((sorted.length * (i + 1)) / 8))),
  );
  const cards = [
    {
      name: 'Contacted',
      icon: Phone,
      value: count,
      color: '#1685fa',
      values: trends.map((t) => t.count),
    },
    {
      name: 'Resolved',
      icon: CircleCheck,
      value: resolved,
      color: '#0bad52',
      values: trends.map((t) => t.resolved),
    },
    {
      name: 'Provisional rescue',
      icon: Target,
      value: rate === null ? '—' : rate.toFixed(1) + '%',
      color: '#9439ed',
      values: trends.map((t) => t.rate ?? 0),
    },
    {
      name: 'Median resolution',
      icon: Clock3,
      value: median === null ? '—' : Math.round(median) + ' min',
      color: '#f48318',
      values: trends.map((t) => t.median ?? 0),
    },
  ];
  return (
    <section className="stats surface" aria-label="Shipment metrics">
      {cards.map(({ name, icon: Icon, value, color, values }, i) => (
        <div
          key={name}
          title={
            i === 2
              ? 'Provisional recoveries / contacted shipments'
              : 'Cumulative by shipment opening time'
          }
        >
          <div className="metric">
            <Icon size={19} />
            {name}
          </div>
          <strong>{value}</strong>
          {cases.length >= 2 && <Spark values={values} color={color} id={i} />}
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
