import { CircleCheck, Clock3, Phone, Target } from 'lucide-react';
import { metrics, outcomes, type Item } from './data';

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
  const { count, resolved, rate, median } = metrics(rows);
  const sorted = [...rows].sort((a, b) => a.opened - b.opened);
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
      name: 'Rescue rate',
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
          {rows.length >= 2 && <Spark values={values} color={color} id={i} />}
        </div>
      ))}
    </section>
  );
}

export function Analytics({ rows }: { rows: Item[] }) {
  const m = metrics(rows);
  return (
    <section className="surface report">
      <h2>Confirmed outcomes</h2>
      <p>
        {m.replied} of {m.count} contacted shipments received a reply. {m.rescued} have a confirmed
        recovery action.
      </p>
      {Object.entries(outcomes)
        .slice(0, 4)
        .map(([key, label]) => {
          const n = rows.filter((i) => i.outcome === key).length;
          return (
            <div className="bar" key={key}>
              <span>{label}</span>
              <progress value={n} max={rows.length || 1} />
              <b>{n}</b>
            </div>
          );
        })}
      <h3>How we count a rescue</h3>
      <p>
        Re-attempts, address changes and prepaid switches count after TMS verification. The rescue
        rate uses distinct contacted shipments. Returns count as resolved. Final delivery and RTO
        rates need courier scans.
      </p>
      <p>
        Median resolution measures minutes from case opening to the verified change. Trends show
        cumulative results by case opening time.
      </p>
    </section>
  );
}
