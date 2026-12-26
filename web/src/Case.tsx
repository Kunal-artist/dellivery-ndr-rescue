import { TelegramLogo } from './Telegram';
import { useState } from 'react';
import { PhoneCall, ArrowLeft, Check, Copy, ExternalLink, Info, X } from 'lucide-react';
import {
  api,
  dateLabel,
  fmt,
  langs,
  reasons,
  states,
  outcomes,
  type Detail,
  type Inbox,
} from './data';
import { DeliveryStatus, SyncStatus, type Delivery } from './sync';
import { Transcript, Composer } from './Chat';

function Events({ events }: { events: Detail['timeline'] }) {
  return (
    <ol>
      {events.map(({ at, label, detail }, i) => (
        <li
          key={i}
          className={/rejected|unavailable|lost|needed|not served/i.test(label) ? 'attention' : ''}
        >
          <b>{label}</b>
          {detail === 'Telegram' && (
            <span className="tg-badge">
              <TelegramLogo size={14} />
              Telegram
            </span>
          )}
          <small>
            {dateLabel(at) !== 'Today' && dateLabel(at) + ', '}
            {fmt(at)}
            {detail && detail !== 'Telegram' && ' · ' + (outcomes[detail] || detail)}
          </small>
        </li>
      ))}
    </ol>
  );
}

function PinCheck({ demo }: { demo: boolean }) {
  const [pin, setPin] = useState('');
  const [result, setResult] = useState<'idle' | 'pending' | 'served' | 'unserved' | 'error'>(
    'idle',
  );
  const pending = result === 'pending';
  return (
    <details className="pin-check">
      <summary>Check pincode</summary>
      <small>{demo ? 'Simulator · test PINs only' : 'Live courier coverage'}</small>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          if (pending || !/^[1-9][0-9]{5}$/.test(pin)) return;
          setResult('pending');
          try {
            const data = await api<{ serviceable: boolean; demo: boolean }>('ops/serviceability', {
              pincode: pin,
            });
            if (data.demo !== demo || typeof data.serviceable !== 'boolean') throw new Error();
            setResult(data.serviceable ? 'served' : 'unserved');
          } catch {
            setResult('error');
          }
        }}
      >
        <input
          aria-label="Pincode"
          autoComplete="off"
          inputMode="numeric"
          maxLength={6}
          placeholder="6-digit PIN"
          value={pin}
          disabled={pending}
          onChange={(e) => {
            setResult('idle');
            setPin(e.target.value.replace(/[^0-9]/g, ''));
          }}
        />
        <button disabled={pending || !/^[1-9][0-9]{5}$/.test(pin)}>Check</button>
      </form>
      <div role="status" className={result}>
        {
          {
            pending: 'Checking coverage…',
            served: 'Delivery available',
            unserved: 'Outside delivery area',
            error: 'Coverage unavailable. Try again.',
            idle: '',
          }[result]
        }
      </div>
    </details>
  );
}

export function Information({ data: c, demo }: { data: Detail; demo: boolean }) {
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
      <h2>
        Shipment timeline{' '}
        {c.telegram === 'connected' && (
          <span className="tg-badge">
            <TelegramLogo size={14} />
            Connected
          </span>
        )}
      </h2>
      {c.dispatch_review && ['needs_ops', 'human'].includes(c.status) && (
        <div className="operation uncertain">
          Check the previous attempt with dispatch before contacting the customer. Automatic booking
          is paused.
        </div>
      )}
      {c.proposal && (
        <div className="pending">
          <b>Awaiting confirmation</b>
          <br />
          {outcomes[c.proposal.action]} {Object.values(c.proposal.payload).join(' · ')}
        </div>
      )}

      {c.operations
        .slice()
        .reverse()
        .map((op, i) => (
          <div key={i} className={'operation ' + op.status}>
            <b>
              {outcomes[op.action]} ·{' '}
              {{
                verified: 'Verified',
                pending: 'Applying',
                rejected: 'Rejected',
                uncertain: 'Uncertain',
              }[op.status] || op.status}
            </b>
            {op.booking && (
              <span>
                {op.booking.date} · {op.booking.slot} IST
              </span>
            )}
            {op.confirmed_at && (
              <span>
                {op.action === 'opt_out' ? 'Requested' : 'Customer confirmed'} ·{' '}
                {dateLabel(op.confirmed_at)}, {fmt(op.confirmed_at)}
              </span>
            )}
            <span>
              {op.attempts} TMS {op.attempts === 1 ? 'call' : 'calls'}
              {op.receipt && ' · Local ref ' + op.receipt}
            </span>
            {op.status === 'uncertain' && (
              <span>Check dispatch history before any correction. Further writes are locked.</span>
            )}
            {op.status === 'rejected' && (
              <span>
                {op.action === 'opt_out'
                  ? 'Contact is blocked locally. Verify suppression with dispatch.'
                  : 'Review the rejected instruction with dispatch.'}
              </span>
            )}
          </div>
        ))}
      <PinCheck demo={demo} />
      <Events events={c.timeline} />
      {c.related?.map((item, index) => (
        <details className="other-attempt" key={index}>
          <summary>
            Attempt {item.attempt} · {states[item.status]}
          </summary>
          <Events events={item.timeline} />
        </details>
      ))}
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
                  {copied ? <Check size={14} /> : <Copy size={14} />}
                </button>
              )}
            </dd>
          </div>
        ))}
      </dl>
    </aside>
  );
}

export function Case({
  data: c,
  delivery,
  outside,
  error,
  sync,
  focusReply,
  inbox,
  act,
  back,
  busy,
}: {
  data: Detail;
  delivery: Delivery;
  outside: boolean;
  error?: string;
  sync: { at?: number; error?: string; slow?: boolean };
  focusReply: boolean;
  inbox: Inbox;
  act: (op: string, text?: string) => Promise<void>;
  back: () => void;
  busy: boolean;
}) {
  const [info, setInfo] = useState(false);
  const [resolution, setResolution] = useState('');
  const review = (c.resolved !== null || c.dispatch_review) && c.status === 'human';
  const manual = c.status === 'human',
    available = ['active', 'needs_ops', 'human'].includes(c.status);
  return (
    <section aria-label="Conversation" className={'thread ' + (info ? 'show-info' : '')}>
      <header>
        <button className="back" aria-label="Back to inbox" onClick={back}>
          <ArrowLeft />
        </button>
        <div className="identity">
          <div>
            <h2>{c.name}</h2>
            <span className={'pill ' + c.status}>{states[c.status]}</span>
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
            disabled={busy || !!delivery.pending || (review && !resolution)}
            onClick={() => act(manual ? 'release' : 'claim', review ? resolution : 'ok')}
          >
            {manual ? (review ? 'Close follow-up' : 'Hand back') : 'Take over'}
          </button>
        )}
        <button
          className="infobtn"
          aria-expanded={info}
          aria-label="Shipment details"
          onClick={() => setInfo(!info)}
        >
          {info ? <X size={19} /> : <Info size={19} />}
        </button>
      </header>
      {outside && (
        <div className="outside" role="status">
          <span>{states[c.status]} · Outside this queue</span>
          <button onClick={back}>Return to inbox</button>
        </div>
      )}
      {(sync.error || sync.slow) && <SyncStatus state={sync} />}
      {error && (
        <div className="warning" role="alert">
          {error}
        </div>
      )}
      {inbox.demo && inbox.voice && c.can_ring && (
        <div className="voice-demo">
          <span>No reply yet</span>
          <button
            disabled={busy || !!delivery.pending}
            title="Simulate 60 minutes of silence and ring the customer chat"
            onClick={() => act('voice', 'demo')}
          >
            <PhoneCall size={15} />
            Demo voice call
          </button>
        </div>
      )}
      {c.call && ['ringing', 'answered'].includes(c.call.status) && (
        <div className="voice-demo" role="status">
          <span>
            {c.call.status === 'ringing' ? 'Ringing customer chat…' : 'Voice call answered'}
          </span>
          <a href={'/chat#' + c.token} target="_blank" rel="noreferrer">
            View customer call
          </a>
        </div>
      )}
      <Transcript messages={c.messages} />
      <DeliveryStatus delivery={delivery} />
      {review && (
        <label className="review">
          Verify with dispatch before closing
          <select
            aria-label="Follow-up resolution"
            value={resolution}
            onChange={(e) => setResolution(e.target.value)}
          >
            <option value="">Choose verified outcome</option>
            <option>Dispatch confirmed correction</option>
            {!c.dispatch_review && <option>Customer kept original instruction</option>}
          </select>
        </label>
      )}
      {manual ? (
        <Composer
          key="ops"
          delivery={delivery}
          action="reply"
          templates={c.templates}
          hint=""
          busy={busy}
        />
      ) : inbox.demo && (available || c.status === 'resolved') ? (
        <Composer
          key="demo"
          autoFocus={focusReply}
          delivery={delivery}
          action="simulate"
          hint="Reply as customer…"
          busy={busy}
        />
      ) : (
        <div className="foot">
          {available
            ? c.status === 'active'
              ? 'The agent is handling this chat. Take over to reply yourself.'
              : 'Take over to reply.'
            : states[c.status]}
        </div>
      )}
    </section>
  );
}
