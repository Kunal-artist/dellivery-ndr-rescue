import { useState } from 'react';
import { Clock3, ChevronRight, Search } from 'lucide-react';
import { dateLabel, fmt, states, type Item } from './data';
import { periods, initialPeriod, activityBins, category } from './activityData';

const categories = ['Resolved', 'In conversation', 'Needs ops', 'Closed'];
const colors = ['#197649', '#8dd9af', '#eba826', '#c7d1ce'];
const lines = [
  ['opened', 'Opened', colors[0]],
  ['resolved', 'Resolved', '#d98a06'],
] as const;

function Trend({ rows }: { rows: Item[] }) {
  const [period, setPeriod] = useState(() => initialPeriod(rows, Date.now() / 1000));
  const [hover, setHover] = useState<number | null>(null);
  const bins = activityBins(rows, period, Date.now() / 1000);
  const peak = Math.max(1, ...bins.flatMap((b) => [b.opened, b.resolved]));
  const step = Math.max(1, Math.ceil(peak / 5));
  const ticks = Math.min(5, Math.max(3, Math.ceil(peak / step)));
  const max = ticks * step;
  const x = (i: number) => (i * 100) / (bins.length - 1);
  const y = (v: number) => 100 - (100 * v) / max;
  return (
    <section className="trend">
      <div className="board-heading">
        <h2>Shipment activity</h2>
        <select
          aria-label="Activity period"
          value={period}
          onChange={(e) => {
            setHover(null);
            setPeriod(Number(e.target.value));
          }}
        >
          {periods.map((p, i) => (
            <option key={p.label} value={i}>
              {p.label}
            </option>
          ))}
        </select>
      </div>
      <div className="trend-key">
        {lines.map(([k, label, color]) => (
          <span key={k}>
            <i style={{ background: color }} />
            {label} ({bins.reduce((s, b) => s + b[k], 0)})
          </span>
        ))}
        <small>IST</small>
      </div>
      <div className="plot" role="group" aria-label="Opening and resolution counts by interval">
        {Array.from({ length: ticks + 1 }, (_, i) => (
          <div key={i} className="gridline" style={{ top: y(step * i) + '%' }}>
            <small>{step * i}</small>
          </div>
        ))}
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
          {lines.map(([k, , color]) => {
            const line = bins
              .map((b, i) => {
                if (i === 0) return 'M0 ' + y(b[k]);
                const mid = (x(i) + x(i - 1)) / 2;
                return ['C', mid, y(bins[i - 1][k]), mid, y(b[k]), x(i), y(b[k])].join(' ');
              })
              .join(' ');
            return (
              <g key={k}>
                <defs>
                  <linearGradient id={'area-' + k} x1="0" x2="0" y1="0" y2="1">
                    <stop offset="0" stopColor={color} stopOpacity=".22" />
                    <stop offset="1" stopColor={color} stopOpacity=".02" />
                  </linearGradient>
                </defs>
                <path fill={'url(#area-' + k + ')'} d={line + ' L100 100 L0 100 Z'} />
                <path
                  fill="none"
                  stroke={color}
                  strokeWidth="2.4"
                  vectorEffect="non-scaling-stroke"
                  d={line}
                />
              </g>
            );
          })}
        </svg>
        {bins.map((b, i) => (
          <div className="sample" key={i} style={{ left: x(i) + '%' }}>
            {lines.map(([k, , color]) => (
              <i key={k} style={{ top: y(b[k]) + '%', background: color }} />
            ))}
            <small>{b.label}</small>
            <button
              type="button"
              className="point"
              aria-label={b.label + ' IST, ' + b.opened + ' opened, ' + b.resolved + ' resolved'}
              style={{ width: 'min(65px, 7vw)' }}
              onMouseEnter={() => setHover(i)}
              onMouseLeave={() => setHover(null)}
              onFocus={() => setHover(i)}
              onBlur={() => setHover(null)}
              onClick={() => setHover(i)}
            />
            {hover === i && (
              <span
                className="chart-tip"
                style={{
                  transform:
                    x(i) < 30
                      ? 'translateX(-10%)'
                      : x(i) > 70
                        ? 'translateX(-90%)'
                        : 'translateX(-50%)',
                }}
              >
                {b.label} IST
                <br />
                {b.opened} opened · {b.resolved} resolved
              </span>
            )}
          </div>
        ))}
      </div>
    </section>
  );
}

export function Activity({
  rows,
  currentIds,
  open,
}: {
  rows: Item[];
  currentIds: Set<string>;
  open: (id: string) => void;
}) {
  const [group, setGroup] = useState<number | null>(null);
  const [query, setQuery] = useState('');
  const [limit, setLimit] = useState(50);
  const counts = [0, 0, 0, 0];
  const needle = query.trim().toLowerCase();
  const matches = rows.filter((i) => {
    const c = category(i);
    counts[c]++;
    return (
      (group === null || group === c) &&
      [i.awb, i.brand, i.name, i.last, states[i.status]].some((value) =>
        value?.toLowerCase().includes(needle),
      )
    );
  });
  const range = (i: number) =>
    (100 * counts.slice(0, i).reduce((a, b) => a + b, 0)) / (rows.length || 1);
  const fill = rows.length
    ? 'conic-gradient(' +
      colors.map((c, i) => c + ' ' + range(i) + '% ' + range(i + 1) + '%').join(',') +
      ')'
    : 'var(--line)';
  return (
    <div className="report">
      <div className="board surface">
        <Trend rows={rows} />
        <section className="case-status">
          <h2>Case status</h2>
          <div className="status-body">
            <div className="ring" style={{ background: fill }}>
              <div>
                <strong>{rows.length}</strong>
                {rows.length === 1 ? 'case' : 'cases'}
              </div>
            </div>
            <div className="status-key">
              {categories.map((label, i) => (
                <button
                  key={label}
                  aria-pressed={i === group}
                  onClick={() => {
                    setGroup(group === i ? null : i);
                    setLimit(50);
                  }}
                >
                  <i style={{ background: colors[i] }} />
                  {label}
                  <b>{counts[i]}</b>
                  <ChevronRight size={15} />
                </button>
              ))}
            </div>
          </div>
        </section>
      </div>
      <section className="ledger surface">
        <div className="board-heading">
          <h2>Latest shipment activity</h2>
          {group !== null && (
            <button className="clear-group" onClick={() => setGroup(null)}>
              {categories[group]} ×
            </button>
          )}
          <span>
            {matches.length} {matches.length === 1 ? 'case' : 'cases'}
          </span>
          <label className="activity-search">
            <Search size={17} />
            <input
              aria-label="Search cases"
              placeholder="Search cases…"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setLimit(50);
              }}
            />
          </label>
        </div>
        <div className="ledger-head">
          <span>Time (IST)</span>
          <span>Shipment</span>
          <span>Status</span>
          <span>Last event</span>
        </div>
        {matches.slice(0, limit).map((i) => (
          <button className="activity" key={i.id} onClick={() => open(i.id)}>
            <span className="event-time">
              <Clock3 size={15} />
              {dateLabel(i.updated) !== 'Today' && dateLabel(i.updated) + ' · '}
              {fmt(i.updated)}
            </span>
            <span className="event-person">
              <span aria-hidden="true">
                {i.name
                  .split(/\s+/)
                  .slice(0, 2)
                  .map((w) => w[0])
                  .join('')}
              </span>
              <b>
                {i.name}
                <small>
                  …{i.awb.slice(-6)} · Attempt {i.attempt}
                  {i.contacted && !currentIds.has(i.id) ? ' · Historical' : ''}
                </small>
              </b>
            </span>
            <span className={'pill ' + i.status}>{states[i.status]}</span>
            <span className="event-name">{i.sync_issue ? 'Verify TMS update' : i.last}</span>
            <ChevronRight size={17} />
          </button>
        ))}
        {!matches.length && <p className="foot">No matching activity</p>}
        {matches.length > limit && (
          <button className="more-events" onClick={() => setLimit(limit + 50)}>
            Show more cases
          </button>
        )}
      </section>
    </div>
  );
}
