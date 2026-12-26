import { useState, useEffect, useRef, useMemo, useCallback, memo } from 'react';
import { createRoot } from 'react-dom/client';
import {
  Package,
  RotateCcw,
  Mail,
  Zap,
  ChartNoAxesColumn,
  Settings,
  Funnel,
  Plus,
  Search,
  X,
  ChevronRight,
  PhoneMissed,
  MapPin,
  Banknote,
  CalendarClock,
  PackageX,
  type LucideIcon,
} from 'lucide-react';
import { useDelivery, usePoll, SyncStatus } from './sync';
import { TelegramLogo, TelegramDemo } from './Telegram';
import { SettingsPage } from './Settings';
import { Activity } from './Activity';
import { Customer } from './Chat';
import { Workspace } from './Workspace';
import { Case, Information } from './Case';
import { Analytics, Stats } from './Stats';
import {
  api,
  demoToken,
  needsOps,
  reasons,
  langs,
  states,
  fmt,
  type Item,
  currentShipments,
  outcomes,
  type Detail,
  type Inbox,
} from './data';
import './styles.css';
import './activity.css';
import './integrations.css';

const tabs = ['Inbox', 'Activity', 'Analytics'];
const icons = [Mail, Zap, ChartNoAxesColumn];
const issueIcons: Record<string, LucideIcon> = {
  CUSTOMER_NOT_REACHABLE: PhoneMissed,
  ADDRESS_ISSUE: MapPin,
  COD_NOT_READY: Banknote,
  FUTURE_DELIVERY_REQUESTED: CalendarClock,
  CUSTOMER_REFUSED: PackageX,
};
function priority(i: Item) {
  return ['uncertain', 'stopping', 'needs_ops', 'human'].indexOf(i.status);
}
function urgent(i: Item) {
  return (
    i.sync_issue ||
    i.status === 'uncertain' ||
    i.status === 'stopping' ||
    (needsOps(i) && Date.now() / 1000 - i.updated >= 1800)
  );
}
function age(i: Item) {
  if (['stopped', 'closed', 'resolved'].includes(i.status)) return fmt(i.updated);
  const min = Math.max(0, Math.floor((Date.now() / 1000 - i.updated) / 60));
  return (
    (min < 60
      ? min + 'm'
      : min < 1440
        ? Math.floor(min / 60) + 'h'
        : Math.floor(min / 1440) + 'd') + ' waiting'
  );
}
const blank = { brand: '', issue: '', lang: '', status: '' };

// Typing in the composer must not rebuild a 2,000-row queue.
const ShipmentList = memo(function ShipmentList({
  list,
  id,
  select,
}: {
  list: Item[];
  id: string;
  select: (id: string) => void;
}) {
  return (
    <div className="list">
      {list.map((i) => (
        <button
          key={i.id}
          className={'row ' + (i.id === id ? 'selected' : '')}
          onClick={() => select(i.id)}
        >
          <span className="row-text">
            <b>{i.name}</b>
            <small>
              {reasons[i.issue] || i.issue}, {langs[i.lang] || i.lang}
            </small>
          </span>
          <span className="row-meta">
            <span className={'pill ' + (i.status === 'resolved' ? i.outcome : i.status)}>
              {i.status === 'resolved' && i.outcome
                ? i.outcome === 'reattempt'
                  ? 'Rescheduled'
                  : i.outcome === 'rto'
                    ? 'RTO confirmed'
                    : outcomes[i.outcome]
                : i.status === 'stopped' && i.sync_issue
                  ? 'Verify opt-out'
                  : states[i.status]}
            </span>
            <small className={urgent(i) ? 'urgent' : ''}>
              …{i.awb.slice(-6)} · {age(i)}
            </small>
          </span>
        </button>
      ))}
      {!list.length && <p className="foot">No matching shipments</p>}
    </div>
  );
});

function Entry() {
  const [ready, setReady] = useState(() => location.pathname === '/operator' || !!demoToken());
  const [failure, setFailure] = useState('');
  useEffect(() => {
    if (ready) return;
    const controller = new AbortController();
    api<{ token: string | null }>('demo', {}, '', controller.signal)
      .then(({ token }) => {
        if (controller.signal.aborted) return;
        if (token) sessionStorage.setItem('demo', token);
        setReady(true);
      })
      .catch((e) => {
        if (!controller.signal.aborted) setFailure(e.message || 'Could not open the desk.');
      });
    return () => controller.abort();
  }, [ready]);
  if (ready) return <App />;
  return (
    <div className="login" role="status">
      {failure ? (
        <div className="surface startup">
          <p>{failure}</p>
          <button onClick={() => location.reload()}>Try again</button>
        </div>
      ) : (
        'Opening rescue desk…'
      )}
    </div>
  );
}

function App() {
  const guest = demoToken();
  async function leaveDesk() {
    if (guest) {
      setBusy(true);
      try {
        const result = await fetch('/api/demo', {
          method: 'DELETE',
          headers: { Authorization: 'Bearer ' + guest },
          signal: AbortSignal.timeout(10000),
        });
        if (!result.ok && result.status !== 401) throw Error();
      } catch {
        setError('Could not restart the demo. Please try again.');
        setBusy(false);
        return;
      }
      sessionStorage.removeItem('demo');
    } else sessionStorage.removeItem('ops');
    location.reload();
  }
  const [selected, setSelected] = useState(''),
    [query, setQuery] = useState(''),
    [tab, setTab] = useState(0);
  const [error, setError] = useState(''),
    [login, setLogin] = useState(false),
    [busy, setBusy] = useState(false);
  const [filters, setFilters] = useState(blank),
    [popup, setPopup] = useState(''),
    [section, setSection] = useState(0);
  const [mobile, setMobile] = useState(false);
  const [newCaseId, setNewCaseId] = useState('');
  const [account, setAccount] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const feed = usePoll<Inbox>(login ? '' : 'ops');
  const inbox = feed.data;
  const [initial, setInitial] = useState(true);
  useEffect(() => {
    if (initial && inbox) {
      setSelected(inbox.cases[0]?.id ?? '');
      setInitial(false);
    }
  }, [inbox, initial]);
  function report(e: unknown) {
    const msg = (e as Error).message;
    if (msg === 'login' && guest) {
      sessionStorage.removeItem('demo');
      location.reload();
      return;
    }
    if (msg === 'login') {
      setLogin(true);
      setError(sessionStorage.getItem('ops') ? 'Check your operator token.' : '');
    } else setError(msg);
  }
  useEffect(() => {
    if (popup) dialog.current?.showModal();
  }, [popup]);
  const { history, rows, cohort, currentIds } = useMemo(() => {
    const matches = (i: Item) =>
      Object.entries(filters).every(
        ([key, value]) => !value || i[key as keyof typeof filters] === value,
      );
    const history = inbox?.cases ?? [];
    const rows = history.filter(matches);
    const latest = currentShipments(history);
    const currentIds = new Set(latest.map((i) => i.id));
    const cohort = latest.filter(matches);
    return { history, rows, cohort, currentIds };
  }, [inbox, filters]);
  const groups = useMemo(() => {
    const needle = query.toLowerCase().trim();
    const searched = rows.filter((i) =>
      (i.awb + ' ' + i.name + ' ' + i.brand).toLowerCase().includes(needle),
    );
    return [
      searched,
      searched.filter(needsOps).sort((a, b) => priority(a) - priority(b) || a.updated - b.updated),
      searched.filter((i) => i.status === 'active'),
      searched.filter((i) => i.status === 'resolved'),
    ];
  }, [rows, query]);
  const list = groups[tab];
  const id = selected;
  const resource = !login && !section && id ? 'ops/' + id : '';
  const detailPoll = usePoll<Detail>(resource);
  const detail = detailPoll.data;
  const [actions, setActions] = useState<Record<string, string>>({});
  const wake = () => {
    feed.refresh();
    detailPoll.refresh();
  };
  const delivery = useDelivery(resource, detail, detailPoll.accept, wake);
  const actionBusy = actions[id] === 'pending';
  useEffect(() => {
    if (feed.error === 'login' || detailPoll.error === 'login') report(Error('login'));
  }, [feed.error, detailPoll.error]);
  function back() {
    setSelected('');
    setMobile(false);
    setNewCaseId('');
  }
  const select = useCallback((cid: string, created = false) => {
    setNewCaseId(created ? cid : '');
    setSelected(cid);
    setMobile(true);
    setSection(0);
  }, []);
  async function act(action: string, text = 'ok') {
    const update = (value: string) => setActions((old) => ({ ...old, [id]: value }));
    update('pending');
    try {
      const next = await api<Detail>(resource + '/' + action, {
        text,
        expected_version: detail?.version,
      });
      detailPoll.accept(next);
      update('');
    } catch (e) {
      update((e as Error).message);
    } finally {
      wake();
    }
  }
  async function create(reason: string) {
    setBusy(true);
    try {
      const next = await api<{ id: string }>('ops', { reason });
      setFilters(blank);
      setQuery('');
      setTab(0);
      feed.refresh();
      select(next.id, true);
      dialog.current?.close();
    } catch (e) {
      report(e);
      dialog.current?.close();
    } finally {
      setBusy(false);
    }
  }
  if (login)
    return (
      <div className="login">
        <form
          className="surface"
          onSubmit={(e) => {
            e.preventDefault();
            sessionStorage.setItem('ops', String(new FormData(e.currentTarget).get('token')));
            setError('');
            setLogin(false);
          }}
        >
          <Package color="#2f635c" />
          <h2>Rescue desk</h2>
          <label>
            Operator token
            <input name="token" type="password" required />
          </label>
          {error && <p role="alert">{error}</p>}
          <button className="dark">Sign in</button>
        </form>
      </div>
    );
  if (!inbox)
    return (
      <div className="login" role="status">
        {feed.error
          ? 'Connection interrupted · retrying'
          : feed.slow
            ? 'Connecting to the rescue desk…'
            : 'Loading rescue inbox…'}
      </div>
    );
  const count = Object.values(filters).filter(Boolean).length;
  const brands = Array.from(new Set(inbox.cases.map((c) => c.brand))).sort();
  const options = {
    brand: Object.fromEntries(brands.map((b) => [b, b])),
    issue: reasons,
    lang: langs,
    status: states,
  };
  const fields = { brand: 'Brand', issue: 'Issue', lang: 'Language', status: 'Status' };
  return (
    <>
      <nav>
        <h1>Dellivery NDR Rescue</h1>
        <div className="navigation">
          {tabs.map((name, i) => {
            const Icon = icons[i];
            return (
              <button
                key={name}
                aria-label={name}
                className={section === i ? 'on' : ''}
                onClick={() => {
                  setSection(i);
                  back();
                  setAccount(false);
                }}
              >
                <Icon size={20} />
                <span>{name}</span>
              </button>
            );
          })}
          <a
            href={location.pathname === '/operator' ? '/settings#operator' : '/settings'}
            className="settings-link"
            title="Settings"
            aria-label="Settings"
          >
            <Settings size={18} />
          </a>
        </div>
        <div className="mode">
          <span>{guest ? 'Private demo' : inbox.demo ? 'Simulator' : 'TMS live'}</span>
          <SyncStatus state={feed} />
        </div>
        <div className="tools">
          {guest && inbox.telegram && (
            <button
              className="tg-trigger"
              title="Try Telegram"
              aria-label="Try Telegram"
              onClick={() => setPopup('Try Telegram')}
            >
              <TelegramLogo size={20} />
              <span>Try Telegram</span>
            </button>
          )}
          <button
            onClick={() => setPopup('Filters')}
            title="Filters"
            aria-label={'Filters' + (count ? ' (' + count + ')' : '')}
          >
            <Funnel size={15} />
            <span>Filters</span>
            {count ? ' (' + count + ')' : ''}
          </button>
          {inbox.demo && (
            <button
              className="dark"
              aria-label="New case"
              title="New case"
              onClick={() => setPopup('New case')}
            >
              <Plus size={17} />
              <span>New case</span>
            </button>
          )}
        </div>
        {(guest || sessionStorage.getItem('ops')) && (
          <div
            className="account"
            onKeyDown={(e) => {
              if (e.key === 'Escape') setAccount(false);
            }}
            onBlur={(e) => {
              if (!e.currentTarget.contains(e.relatedTarget)) setAccount(false);
            }}
          >
            <button
              className="avatar"
              aria-label={guest ? 'Demo options' : 'Account'}
              title={guest ? 'Demo options' : 'Account'}
              aria-expanded={account}
              onClick={() => setAccount(!account)}
            >
              {guest ? <RotateCcw size={16} /> : 'OP'}
            </button>
            {account && (
              <button className="signout" disabled={busy} onClick={leaveDesk}>
                {guest ? 'Restart demo' : 'Sign out'}
              </button>
            )}
          </div>
        )}
      </nav>
      <main
        className={section === 1 ? 'activity-page' : mobile && section === 0 ? 'mobile-open' : ''}
      >
        <h2 className="sr-only">{section ? tabs[section] : 'Rescue inbox'}</h2>
        {(error || feed.error || inbox.warnings.length > 0) && (
          <div role="alert" className="warning">
            {error ||
              (feed.error
                ? 'Showing the last saved inbox.'
                : 'Connection interrupted · retrying ' + inbox.warnings.join(', '))}
            {error && <button onClick={() => setError('')}>Dismiss</button>}
          </div>
        )}
        <Stats
          rows={cohort}
          waiting={
            rows.filter((i) => i.status === 'needs_ops' || i.status === 'uncertain' || i.sync_issue)
              .length
          }
        />
        {section === 0 ? (
          <Workspace
            queue={
              <section className="queue" aria-label="Shipments">
                <label className="search">
                  <Search size={19} />
                  <input
                    placeholder="Search shipments"
                    type="search"
                    aria-label="Search shipments"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                  />
                </label>
                <div className="tabs">
                  {['All', 'Needs ops', 'Active', 'Resolved'].map((s, i) => (
                    <button
                      aria-label={s + ' (' + groups[i].length + ')'}
                      aria-pressed={tab === i}
                      className={tab === i ? 'chosen' : ''}
                      key={s}
                      onClick={() => setTab(i)}
                    >
                      {s} <span>({groups[i].length})</span>
                    </button>
                  ))}
                </div>
                <ShipmentList list={list} id={id} select={select} />
              </section>
            }
            conversation={
              id && detail?.id === id ? (
                <Case
                  key={id}
                  focusReply={id === newCaseId}
                  data={detail}
                  inbox={inbox}
                  delivery={delivery}
                  outside={!list.some((i) => i.id === id)}
                  error={actionBusy ? '' : actions[id]}
                  sync={detailPoll}
                  act={act}
                  busy={actionBusy}
                  back={back}
                />
              ) : (
                <div className="empty">
                  <div role="status">
                    {id
                      ? detailPoll.error
                        ? 'Shipment unavailable. Retrying…'
                        : 'Loading case…'
                      : 'Select a shipment to view its conversation.'}
                    {id && <button onClick={back}>Back to inbox</button>}
                  </div>
                </div>
              )
            }
            timeline={
              detail && detail.id === id ? (
                <Information key={id} data={detail} demo={inbox.demo} />
              ) : (
                <aside className="info">
                  <h2>Shipment timeline</h2>
                  <p className="foot">
                    {id ? 'Loading timeline…' : 'Select a shipment to see its history.'}
                  </p>
                </aside>
              )
            }
          />
        ) : section === 1 ? (
          <Activity
            rows={rows}
            currentIds={currentIds}
            open={(id) => {
              setTab(0);
              setQuery('');
              select(id);
            }}
          />
        ) : (
          <Analytics rows={cohort} history={history} demo={inbox.demo} />
        )}
      </main>
      <dialog ref={dialog} aria-labelledby="dialog-title" onClose={() => setPopup('')}>
        <header>
          <h2 id="dialog-title">
            {popup === 'Try Telegram' && <TelegramLogo size={23} />} {popup}
          </h2>
          <button aria-label="Close" onClick={() => dialog.current?.close()}>
            <X />
          </button>
        </header>
        {popup === 'Try Telegram' ? (
          <TelegramDemo
            detail={detail?.id === id ? detail : undefined}
            close={() => dialog.current?.close()}
            select={(cid) => {
              setFilters(blank);
              setTab(0);
              setQuery('');
              feed.refresh();
              select(cid);
            }}
          />
        ) : popup === 'Filters' ? (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              setFilters(Object.fromEntries(new FormData(e.currentTarget)) as typeof blank);
              setTab(0);
              dialog.current?.close();
            }}
          >
            {(Object.keys(fields) as Array<keyof typeof fields>).map((k) => (
              <label key={k}>
                {fields[k]}
                <select name={k} defaultValue={filters[k]}>
                  <option value="">All</option>
                  {Object.entries(options[k]).map(([id, name]) => (
                    <option key={id} value={id}>
                      {name}
                    </option>
                  ))}
                </select>
              </label>
            ))}
            <div className="actions">
              <button
                type="button"
                onClick={() => {
                  setFilters(blank);
                  dialog.current?.close();
                }}
              >
                Reset
              </button>
              <button className="dark">Apply filters</button>
            </div>
          </form>
        ) : (
          popup && (
            <>
              <p>
                Choose an issue to start a simulated chat. The agent detects the language from the
                customer’s reply.
              </p>
              <div className="issues">
                {Object.entries(reasons).map(([id, name]) => {
                  const Icon = issueIcons[id] ?? Package;
                  return (
                    <button key={id} disabled={busy} onClick={() => create(id)}>
                      <Icon size={18} aria-hidden="true" />
                      {name}
                      <ChevronRight size={16} aria-hidden="true" />
                    </button>
                  );
                })}
              </div>
            </>
          )
        )}
      </dialog>
    </>
  );
}
createRoot(document.getElementById('root')!).render(
  location.pathname === '/settings' ? (
    <SettingsPage />
  ) : location.pathname === '/chat' ? (
    <Customer />
  ) : (
    <Entry />
  ),
);
