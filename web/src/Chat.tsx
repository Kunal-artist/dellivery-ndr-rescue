import { Voice } from './Voice';
import { Languages, Send, Check } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { usePoll, useDelivery, DeliveryStatus, type Delivery } from './sync';
import { api, closed, dateLabel, fmt, states, type Chat, type Msg } from './data';

export function Transcript({ messages }: { messages: Msg[] }) {
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const transcript = end.current?.parentElement;
    if (transcript) transcript.scrollTop = transcript.scrollHeight;
  }, [messages.length]);
  return (
    <div className="transcript" aria-live="polite">
      {messages.map((m, i) => {
        const mine = m.actor === 'customer';
        return (
          <div key={i}>
            {(i === 0
              ? dateLabel(m.at) !== 'Today'
              : dateLabel(messages[i - 1].at) !== dateLabel(m.at)) && (
              <div className="day">{dateLabel(m.at)}</div>
            )}
            <div className={mine ? 'mine message' : 'message'}>
              <div className="bubble" title={fmt(m.at)}>
                {m.actor === 'ops' && <small>Operator</small>}
                {m.text}
              </div>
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
  const custom = !!templates && delivery.draft('replyMode') === 'custom';
  const role = custom ? 'custom' : action;
  const text = delivery.draft(role);
  const setText = (value: string) => delivery.write(role, value);
  const stop = text.trim().toUpperCase() === 'STOP' && !templates;
  const disabled = busy || (!!delivery.pending && !stop);
  return (
    <form
      className="composer"
      onSubmit={(e) => {
        e.preventDefault();
        if (text.trim() && !disabled) {
          setText('');
          delivery.send(text.trim(), role, custom ? undefined : templates?.[text]);
        }
      }}
    >
      {templates && (
        <div className="reply-mode">
          <span>{custom ? 'Operator reply' : 'Quick replies'}</span>
          <button
            type="button"
            disabled={disabled}
            onClick={() => delivery.write('replyMode', custom ? '' : 'custom')}
          >
            {custom ? 'Use quick replies' : 'Write a reply'}
          </button>
        </div>
      )}
      {!custom && templates?.[text] && (
        <div className="preview">
          <b>Customer will see</b> {templates[text]}
        </div>
      )}
      {templates && !custom ? (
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
          autoFocus={autoFocus || custom}
          aria-label={custom ? 'Operator reply' : hint}
          placeholder={custom ? 'Write to customer…' : hint}
          required
          readOnly={custom && disabled}
          maxLength={custom ? 400 : 1500}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
      )}
      <button className="send" disabled={disabled} aria-label="Send message">
        Send
      </button>
    </form>
  );
}

const stopHelp: Record<string, string> = {
  en: 'Type STOP to stop receiving messages.',
  hinglish: 'Messages band karne ke liye STOP likhein.',
  hi: 'संदेश बंद करने के लिए STOP लिखें।',
  ta: 'செய்திகளை நிறுத்த STOP என அனுப்பவும்.',
};
function TelegramLink({ token, state }: { token: string; state: Chat['telegram'] }) {
  const [link, setLink] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  useEffect(() => {
    if (!link) return;
    const timeout = window.setTimeout(() => setLink(''), 295000);
    return () => window.clearTimeout(timeout);
  }, [link]);
  async function connect() {
    setBusy(true);
    setError(false);
    try {
      const { url } = await api<{ url: string }>('chat/telegram', {}, token);
      if (!/^https:\/\/t\.me\/[\w]+\?start=[\w-]+$/.test(url)) throw Error();
      setLink(url);
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }
  if (state === 'connected')
    return (
      <div className="telegram" role="status">
        <Check size={15} />
        Telegram connected · Send /unlink to disconnect
      </div>
    );
  return (
    <div className="telegram">
      {link ? (
        <>
          <a href={link} target="_blank" rel="noreferrer">
            <Send size={16} />
            Open Telegram
          </a>
          <small>Tap Start within 5 minutes. Keep this link private.</small>
        </>
      ) : (
        <>
          <button onClick={connect} disabled={busy}>
            <Send size={16} />
            {busy ? 'Creating link…' : 'Continue in Telegram'}
          </button>
          <small role={error ? 'alert' : undefined}>
            {error ? 'Could not create link. Please retry.' : 'Demo only · Use fictional details'}
          </small>
        </>
      )}
    </div>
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
          <div>
            <h1>{chat?.brand || 'Dellivery'}</h1>
            <small>Delivery help by Dellivery</small>
          </div>
          {chat?.status === 'active' && (
            <label className="language" title="Change language">
              <Languages size={19} />
              <select
                aria-label="Change language"
                disabled={busy}
                value=""
                onChange={(e) => send(e.currentTarget.value)}
              >
                <option value="" disabled>
                  Language
                </option>
                {(chat.languages ?? (['en', 'hinglish', 'hi', 'ta'] as const)).map((code) => {
                  const lang = { en: 'English', hinglish: 'Hinglish', hi: 'हिंदी', ta: 'தமிழ்' }[
                    code
                  ];
                  return <option key={lang}>{lang}</option>;
                })}
              </select>
            </label>
          )}
        </header>
        {chat?.telegram && <TelegramLink token={token} state={chat.telegram} />}
        {poll.error && (
          <div className="warning" role="alert">
            {poll.error.includes('expired') ? poll.error : 'Connection interrupted · retrying'}
          </div>
        )}
        {!chat && !poll.error && <div className="foot">Loading conversation…</div>}
        {chat && (
          <>
            {chat.call && ['ringing', 'answered'].includes(chat.call.status) && (
              <Voice
                call={chat.call}
                languages={chat.languages}
                token={token}
                accept={poll.accept}
                refresh={poll.refresh}
                stop={() => send('STOP')}
              />
            )}
            <Transcript messages={chat.messages} />
            <DeliveryStatus delivery={delivery} />
            {['pending', 'uncertain', 'stopping'].includes(chat.status) && (
              <div className="warning" role="status">
                {chat.status === 'stopping'
                  ? 'Opt-out saved. Syncing with the courier.'
                  : 'Checking with the courier. Please don’t resend your confirmation.'}
              </div>
            )}
            {!done && chat.status === 'active' && chat.choices.length > 0 && (
              <div className="choices">
                {chat.choices.map((s) => (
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
                  {(chat.status === 'resolved' || chat.status === 'closed') && (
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
              <footer>
                <Composer hint="Message" delivery={delivery} busy={false} />
                <small>{stopHelp[chat.lang] || stopHelp.en}</small>
              </footer>
            )}
          </>
        )}
      </section>
    </div>
  );
}
