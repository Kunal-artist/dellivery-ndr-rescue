import { useEffect, useRef, useState } from 'react';
import { CheckCheck, Package, Send, ShieldCheck } from 'lucide-react';
import { api, closed, dateLabel, fmt, states, type Chat, type Msg } from './data';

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
  send,
  hint,
  templates,
  busy,
}: {
  autoFocus?: boolean;
  send: (s: string) => Promise<void>;
  hint: string;
  templates?: Record<string, string>;
  busy: boolean;
}) {
  const [text, setText] = useState('');
  return (
    <form
      className="composer"
      onSubmit={async (e) => {
        e.preventDefault();
        if (text.trim() && !busy) {
          setText('');
          await send(text.trim());
        }
      }}
    >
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
      <button className="send" disabled={busy} aria-label="Send message">
        <Send size={20} />
      </button>
    </form>
  );
}

export function Customer() {
  const [chat, setChat] = useState<Chat>(),
    [error, setError] = useState(''),
    [busy, setBusy] = useState(false);
  const token = location.hash.slice(1);
  useEffect(() => {
    let active = true;
    async function refresh() {
      try {
        const c = await api<Chat>('chat', undefined, token);
        if (active) {
          setChat(c);
          setError('');
        }
      } catch (e) {
        if (active) setError((e as Error).message);
      }
    }
    refresh();
    const timer = setInterval(refresh, 3000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [token]);
  async function send(text: string) {
    setBusy(true);
    try {
      setChat(await api<Chat>('chat', { text }, token));
      setError('');
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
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
        {error && <div className="warning">{error}</div>}
        {chat && (
          <>
            <Transcript messages={chat.messages} customer />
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
                  <Composer hint="Request a correction…" send={send} busy={busy} />
                )}
                <div className="foot">
                  {states[chat.status]}
                  {chat.status === 'resolved' && (
                    <button disabled={busy} onClick={() => send('STOP')}>
                      Stop future messages
                    </button>
                  )}
                </div>
              </>
            ) : (
              <Composer hint="Message" send={send} busy={busy} />
            )}
          </>
        )}
      </section>
    </div>
  );
}
