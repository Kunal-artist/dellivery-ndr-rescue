import { useEffect, useState } from 'react';
import { ArrowUpRight, Check } from 'lucide-react';
import { api, reasons, type Chat, type Detail } from './data';

const logo = new URL('./telegram.svg', import.meta.url).href;

export function TelegramLogo({ size = 19 }: { size?: number }) {
  return <img src={logo} width={size} height={size} alt="" aria-hidden="true" />;
}

async function invite(token: string) {
  const { url } = await api<{ url: string }>('chat/telegram', {}, token);
  if (!/^https:\/\/t\.me\/[\w]+\?start=[\w-]+$/.test(url)) throw Error();
  return url;
}

function useLink() {
  const [link, setLink] = useState('');
  useEffect(() => {
    if (!link) return;
    const timer = window.setTimeout(() => setLink(''), 295000);
    return () => window.clearTimeout(timer);
  }, [link]);
  return { link, setLink };
}

function OpenTelegram({ link }: { link: string }) {
  return (
    <a className="open-telegram" href={link} target="_blank" rel="noreferrer">
      <TelegramLogo />
      Open Telegram
      <ArrowUpRight size={16} />
    </a>
  );
}

export function TelegramLink({ token, state }: { token: string; state: Chat['telegram'] }) {
  const { link, setLink } = useLink();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  async function connect() {
    setBusy(true);
    setError(false);
    try {
      setLink(await invite(token));
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }
  if (state === 'connected')
    return (
      <div className="telegram" role="status">
        <TelegramLogo /> Telegram connected · Send /unlink to disconnect
      </div>
    );
  return (
    <div className="telegram">
      {link ? (
        <>
          <OpenTelegram link={link} />
          <small>Tap Start within 5 minutes. Keep this link private.</small>
        </>
      ) : (
        <>
          <button onClick={connect} disabled={busy}>
            <TelegramLogo />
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

export function TelegramDemo({
  select,
  detail,
  close,
}: {
  select: (id: string) => void;
  detail?: Detail;
  close: () => void;
}) {
  const { link, setLink } = useLink();
  const [issue, setIssue] = useState('COD_NOT_READY');
  const [created, setCreated] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const connected = created && detail?.id === created && detail.telegram === 'connected';
  const fresh = detail?.telegram === 'available';
  async function prepare(reuse: boolean) {
    setBusy(true);
    setError('');
    try {
      const id =
        reuse && detail ? detail.id : (await api<{ id: string }>('ops', { reason: issue })).id;
      setCreated(id);
      select(id);
      const chat = await api<Detail>('ops/' + id);
      setLink(await invite(chat.token));
    } catch {
      setError('Could not create a private link. Check the case and try again.');
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="pair-panel">
      {connected ? (
        <>
          <p className="paired" role="status">
            <Check size={17} />
            Telegram connected
          </p>
          <p>Send a message in Telegram. Replies and shipment changes will appear in this inbox.</p>
          <button className="dark" onClick={close}>
            View case
          </button>
        </>
      ) : link ? (
        <>
          <div className="pair-case">
            <TelegramLogo size={36} />
            <div>
              <b>{detail?.id === created ? reasons[detail.issue] : 'Demo shipment'}</b>
              <small>Private link · valid for 5 minutes</small>
            </div>
          </div>
          <p>
            Tap <strong>Start</strong> in Telegram, then reply as the customer. The bot will switch
            to this case if you were already connected.
          </p>
          {detail?.id === created && detail.issue === 'COD_NOT_READY' && (
            <p>Try “UPI link bhej do”, then “हाँ, लिंक भेज दो”.</p>
          )}
          <OpenTelegram link={link} />
          <small>Keep this link private. Use fictional details only.</small>
        </>
      ) : (
        <>
          <p>
            Chat with the delivery agent on Telegram and follow the same case here. No real order or
            payment is involved.
          </p>
          {fresh && (
            <button disabled={busy} onClick={() => prepare(true)}>
              <TelegramLogo />
              Link selected case · …{detail.awb.slice(-6)}
            </button>
          )}
          <label>
            New demo case
            <select disabled={busy} value={issue} onChange={(e) => setIssue(e.target.value)}>
              {Object.entries(reasons).map(([id, label]) => (
                <option key={id} value={id}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <button className="dark" disabled={busy} onClick={() => prepare(false)}>
            {busy ? 'Preparing…' : 'Create case and link'}
          </button>
          <small>
            Telegram receives your demo chat after you tap Start. Send /unlink to disconnect or STOP
            to opt out.
          </small>
        </>
      )}
      {error && <p role="alert">{error}</p>}
    </div>
  );
}
