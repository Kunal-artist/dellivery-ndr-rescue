import { useState } from 'react';
import {
  ArrowLeft,
  Bot,
  Check,
  Copy,
  ExternalLink,
  MessageSquare,
  Package,
  Truck,
  UserRound,
  Info,
  Clock3,
} from 'lucide-react';
import { dateLabel, fmt, langs, reasons, states, outcomes, type Detail, type Inbox } from './data';
import { Transcript, Composer } from './Chat';

function Information({ data: c }: { data: Detail }) {
  const [copied, setCopied] = useState(false);
  const rows = [
    ['AWB', c.awb],
    ['Brand', c.brand],
    ['COD', '₹' + c.amount.toLocaleString('en-IN')],
    ['Attempt', String(c.attempt)],
    ['Issue', reasons[c.issue]],
    ['Language', langs[c.lang]],
  ];
  return (
    <aside className="info">
      <h3>Shipment details</h3>
      <dl>
        {rows.map(([key, value]) => (
          <div key={key}>
            <dt>{key}</dt>
            <dd>
              {value}
              {key === 'AWB' && (
                <button
                  className="copy"
                  title="Copy AWB"
                  onClick={async () => {
                    await navigator.clipboard.writeText(value);
                    setCopied(true);
                    setTimeout(() => setCopied(false), 1800);
                  }}
                >
                  {copied ? <Check /> : <Copy />}
                </button>
              )}
            </dd>
          </div>
        ))}
      </dl>
      {c.proposal && (
        <div className="pending">
          <b>Awaiting confirmation</b>
          <br />
          {outcomes[c.proposal.action]} {Object.values(c.proposal.payload).join(' · ')}
        </div>
      )}
      {c.operations.map((op, i) => (
        <div key={i} className="pending">
          {outcomes[op.action]} · {op.status} · {op.attempts} TMS{' '}
          {op.attempts === 1 ? 'call' : 'calls'}
        </div>
      ))}
      <hr />
      <h3>Timeline</h3>
      <ol>
        {c.timeline
          .slice()
          .reverse()
          .map(({ at, label, detail }, i) => {
            const Icon = /TMS|delivery/i.test(label)
              ? Truck
              : /confirmed|verified|updated|rescheduled/i.test(label)
                ? Check
                : /received/i.test(label)
                  ? Package
                  : /reminder/i.test(label)
                    ? Clock3
                    : MessageSquare;
            return (
              <li key={i}>
                <span>
                  <Icon size={16} />
                </span>
                <small>
                  {dateLabel(at)}, {fmt(at)}
                </small>
                <b>{label}</b>
                {detail && <small>{outcomes[detail] || detail}</small>}
              </li>
            );
          })}
      </ol>
    </aside>
  );
}

export function Case({
  data: c,
  focusReply,
  inbox,
  act,
  back,
  busy,
}: {
  data: Detail;
  focusReply: boolean;
  inbox: Inbox;
  act: (op: string, text?: string) => Promise<void>;
  back: () => void;
  busy: boolean;
}) {
  const [info, setInfo] = useState(false);
  const manual = c.status === 'human',
    available = ['active', 'needs_ops', 'human'].includes(c.status);
  return (
    <>
      <section className={'thread ' + (info ? 'show-info' : '')}>
        <header>
          <button className="back" aria-label="Back to inbox" onClick={back}>
            <ArrowLeft />
          </button>
          <div className="identity">
            <div>
              <h2>{c.name}</h2>
              <span className={'pill ' + c.status}>
                {c.status === 'active' && <Bot size={16} />}
                {states[c.status]}
              </span>
            </div>
            <small>
              {c.brand} · AWB: {c.awb}
            </small>
          </div>
          <a
            title="Open customer chat"
            aria-label="Open customer chat"
            target="_blank"
            rel="noreferrer"
            href={'/chat#' + c.token}
          >
            <ExternalLink size={17} />
          </a>
          {available && (
            <button
              className="take"
              disabled={busy}
              onClick={() => act(manual ? 'release' : 'claim')}
            >
              <UserRound size={17} />
              {manual ? (c.resolved !== null ? 'Close follow-up' : 'Hand back') : 'Take over'}
            </button>
          )}
          <button className="infobtn" aria-label="Shipment details" onClick={() => setInfo(!info)}>
            <Info size={20} />
          </button>
        </header>
        <Transcript messages={c.messages} />
        {manual ? (
          <Composer
            key="ops"
            send={(v) => act('reply', v)}
            templates={inbox.templates}
            hint=""
            busy={busy}
          />
        ) : inbox.demo && (available || c.status === 'resolved') ? (
          <Composer
            key="demo"
            autoFocus={focusReply}
            send={(v) => act('simulate', v)}
            hint="Reply as customer…"
            busy={busy}
          />
        ) : (
          <div className="foot">{available ? 'Take over to send a reply' : states[c.status]}</div>
        )}
      </section>
      <Information data={c} />
    </>
  );
}
