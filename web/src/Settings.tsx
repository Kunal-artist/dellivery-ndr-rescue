import { useEffect, useRef, useState, type FormEvent } from 'react';
import {
  ArrowLeft,
  CheckCircle2,
  ExternalLink,
  Info,
  PhoneCall,
  ShieldCheck,
  TriangleAlert,
} from 'lucide-react';
import { checkVoice, type CallResult } from './twilio';

export function SettingsPage() {
  const [trial, setTrial] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<CallResult | null>(null);
  const active = useRef<AbortController | null>(null);
  const form = useRef<HTMLFormElement>(null);
  useEffect(() => {
    document.title = 'Voice settings · Dellivery NDR Rescue';
    const clear = () => {
      active.current?.abort();
      active.current = null;
      form.current?.reset();
      setBusy(false);
    };
    window.addEventListener('pagehide', clear);
    return () => {
      window.removeEventListener('pagehide', clear);
      clear();
    };
  }, []);
  function change(real: boolean) {
    form.current?.reset();
    setResult(null);
    setTrial(real);
  }
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (active.current) return;
    const el = e.currentTarget;
    const field = (id: string) => el.querySelector<HTMLInputElement>('#' + id)!;
    const controller = new AbortController();
    active.current = controller;
    setBusy(true);
    setResult(null);
    const request = checkVoice(
      {
        sid: field('sid').value.trim(),
        token: field('token').value.trim(),
        phone: trial
          ? {
              from: field('from').value.trim(),
              to: field('to').value.trim(),
              consent: field('consent').checked,
            }
          : undefined,
      },
      controller.signal,
    );
    // No form values in React state, persistent browser storage, query strings or logs.
    el.reset();
    const outcome = await request;
    if (active.current === controller) {
      setResult(outcome);
      setBusy(false);
      active.current = null;
    }
  }
  return (
    <main className="settings-page">
      <div className="settings-wrap">
        <a className="back-link" href={location.hash === '#operator' ? '/operator' : '/'}>
          <ArrowLeft size={17} />
          Back to inbox
        </a>
        <h1>Settings</h1>
        <p>Test outbound voice with your own Twilio account.</p>
        <div className="settings-grid">
          <section className="surface voice-test">
            <h2>
              <PhoneCall size={20} />
              Twilio Voice
            </h2>
            <div className="voice-modes" role="group" aria-label="Test mode">
              <button aria-pressed={!trial} disabled={busy} onClick={() => change(false)}>
                API simulation
              </button>
              <button aria-pressed={trial} disabled={busy} onClick={() => change(true)}>
                Trial call
              </button>
            </div>
            <p>
              {trial
                ? 'Make one real reminder call, limited to 30 seconds. This uses your trial minutes. Paid accounts are blocked.'
                : 'Test the Calls API with fixed sample numbers. No phone will ring. Use Twilio test credentials only.'}
            </p>
            <form
              ref={form}
              key={String(trial)}
              onSubmit={submit}
              autoComplete="off"
              onChange={() => setResult(null)}
            >
              <label>
                {trial ? 'Trial Account SID' : 'Test Account SID'}
                <input
                  id="sid"
                  autoCapitalize="none"
                  spellCheck={false}
                  autoComplete="off"
                  placeholder="AC…"
                  required
                  disabled={busy}
                  maxLength={34}
                />
              </label>
              <label>
                {trial ? 'Trial Auth Token' : 'Test Auth Token'}
                <input
                  id="token"
                  autoComplete="new-password"
                  type="password"
                  placeholder="32-character token"
                  required
                  disabled={busy}
                  maxLength={32}
                />
              </label>
              {trial && (
                <>
                  <label>
                    Twilio trial number
                    <input
                      type="tel"
                      id="from"
                      autoComplete="off"
                      placeholder="+ and country code"
                      required
                      disabled={busy}
                      maxLength={16}
                    />
                  </label>
                  <label>
                    Your verified phone number
                    <input
                      type="tel"
                      id="to"
                      autoComplete="off"
                      placeholder="+ and country code"
                      required
                      disabled={busy}
                      maxLength={16}
                    />
                  </label>
                  <label className="consent">
                    <input id="consent" type="checkbox" required disabled={busy} />
                    This is my verified phone. I agree to receive one real test call now.
                  </label>
                </>
              )}
              <button className="dark" disabled={busy}>
                {busy
                  ? 'Contacting Twilio…'
                  : trial
                    ? 'Call my verified phone'
                    : 'Run API simulation'}
              </button>
            </form>
            {result && (
              <div role="status" className={'result ' + result.kind}>
                {result.kind === 'ok' ? <CheckCircle2 size={17} /> : <TriangleAlert size={17} />}
                {result.text}
              </div>
            )}
          </section>
          <aside className="surface settings-help">
            <h2>
              <ShieldCheck size={20} />
              Credential privacy
            </h2>
            <p>
              Your browser sends credentials directly to Twilio. The app clears the fields on
              submission and never saves them to the desk.
            </p>
            <p>
              Use a dedicated test or trial account on a trusted device. Never enter production
              credentials. Decline browser password saving.
            </p>
            <hr />
            <h2>
              <Info size={18} />
              Before you test
            </h2>
            {trial ? (
              <p>
                Verify your own phone in Twilio first. Calls to India require a non-Indian caller
                number. Trial eligibility and country restrictions apply.
              </p>
            ) : (
              <p>
                Some newer Twilio accounts don’t offer test credentials. If yours has none, try the
                browser demo or use a dedicated trial account.
              </p>
            )}
            <a
              href={
                trial
                  ? 'https://www.twilio.com/docs/usage/trials/try-out-voice'
                  : 'https://www.twilio.com/docs/iam/test-credentials'
              }
              target="_blank"
              rel="noreferrer"
            >
              Twilio instructions <ExternalLink size={14} />
            </a>
            <hr />
            <h2>No Twilio account?</h2>
            <p>
              Open a new case in the demo inbox and choose <strong>Demo voice call</strong> before
              replying. It rings the browser with no phone charges.
            </p>
          </aside>
        </div>
      </div>
    </main>
  );
}
