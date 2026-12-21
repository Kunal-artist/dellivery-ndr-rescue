import { useEffect, useRef } from 'react';
import { CheckCheck, Package, Send, ShieldCheck } from 'lucide-react';
import { usePoll, useDelivery, DeliveryStatus, type Delivery } from './sync';
import { closed, dateLabel, fmt, states, type Chat, type Msg } from './data';

export function Transcript({
  messages,
  customer = false,
}: {
  messages: Msg[];
  customer?: boolean;
}) {
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const transcript = end.current?.parentElement;
    if (transcript) transcript.scrollTop = transcript.scrollHeight;
  }, [messages.length]);
  return (
    <div className="transcript" aria-live="polite">
      {messages.map((m, i) => {
        const mine = (m.actor === 'customer') === customer;
        return (
          <div key={i}>
            {(!i || dateLabel(messages[i - 1].at) !== dateLabel(m.at)) && (
              <div className="day">{dateLabel(m.at)}</div>
            )}
            <div className={mine ? 'mine message' : 'message'}>
              <div className="bubble">{m.text}</div>
              <small>
                {m.actor === 'ops' ? 'Operator · ' : ''}
                {fmt(m.at)} {mine && <CheckCheck size={15} />}
              </small>
            </div>
          </div>
        );
      })}
      <div ref={end} />
    </div>
  );
}

export function Composer({
  autoFocus = false,
  delivery,
  action = '',
  hint,
  templates,
  busy,
}: {
  autoFocus?: boolean;
  delivery: Delivery;
  action?: string;
  hint: string;
  templates?: Record<string, string>;
  busy: boolean;
}) {
  const text = delivery.draft(action);
  const setText = (value: string) => delivery.write(action, value);
  const stop = text.trim().toUpperCase() === 'STOP' && !templates;
  const disabled = busy || (!!delivery.pending && !stop);
  return (
    <form
      className="composer"
      onSubmit={(e) => {
        e.preventDefault();
        if (text.trim() && !disabled) {
          setText('');
          delivery.send(text.trim(), action, templates?.[text]);
        }
      }}
    >
      {templates?.[text] && (
        <div className="preview">
          <b>Customer will see</b> {templates[text]}
        </div>
      )}
      {templates ? (
        <select
          aria-label="Approved replies"
          required
          value={text}
          onChange={(e) => setText(e.target.value)}
        >
          <option value="">Choose a reply</option>
          {Object.entries(templates).map(([id, msg]) => (
            <option key={id} value={id}>
              {msg}
            </option>
          ))}
        </select>
      ) : (
        <input
          autoFocus={autoFocus}
          aria-label={hint}
          placeholder={hint}
          required
          maxLength={1500}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
      )}
      <button className="send" disabled={disabled} aria-label="Send message">
        <Send size={20} />
      </button>
    </form>
  );
}

export function Customer() {
  const token = location.hash.slice(1);
  const poll = usePoll<Chat>('chat', token);
  const chat = poll.data;
  const delivery = useDelivery('chat', chat, poll.accept, poll.refresh, token);
  const busy = !!delivery.pending;
  const send = (text: string) => delivery.send(text);
  const done = chat && closed(chat.status);
  return (
    <div className="phone-bg">
      <section className="phone">
        <header>
          <Package size={30} />
          <div>
            <h2>
              Dellivery <ShieldCheck size={17} />
            </h2>
            <small>{chat?.brand} · Delivery support</small>
          </div>
        </header>
        {poll.error && (
          <div className="warning" role="alert">
            {poll.error.includes('expired') ? poll.error : 'Connection interrupted · retrying'}
          </div>
        )}
        {!chat && !poll.error && <div className="foot">Loading conversation…</div>}
        {chat && (
          <>
            <Transcript messages={chat.messages} customer />
            <DeliveryStatus delivery={delivery} />
            {['pending', 'uncertain', 'stopping'].includes(chat.status) && (
              <div className="warning" role="status">
                {chat.status === 'stopping'
                  ? 'Opt-out saved. Syncing with the courier.'
                  : 'Checking with the courier. Please don’t resend your confirmation.'}
              </div>
            )}
            {!done && chat.status === 'active' && (
              <div className="choices">
                {(chat.choices.length
                  ? chat.choices
                  : ['English', 'Hinglish', 'हिंदी', 'தமிழ்']
                ).map((s) => (
                  <button disabled={busy} key={s} onClick={() => send(s)}>
                    {s}
                  </button>
                ))}
              </div>
            )}
            {done ? (
              <>
                {chat.status === 'resolved' && (
                  <Composer hint="Request a correction…" delivery={delivery} busy={false} />
                )}
                <div className="foot">
                  {states[chat.status]}
                  {chat.status === 'resolved' && (
                    <button
                      disabled={delivery.pending?.text === 'STOP'}
                      onClick={() => send('STOP')}
                    >
                      Stop future messages
                    </button>
                  )}
                </div>
              </>
            ) : (
              <Composer hint="Message" delivery={delivery} busy={false} />
            )}
          </>
        )}
      </section>
    </div>
  );
}
