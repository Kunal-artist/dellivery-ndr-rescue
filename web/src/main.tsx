import { useState, useEffect, useRef } from 'react';
import { createRoot } from 'react-dom/client';
import {
  Package,
  Mail,
  Zap,
  ChartNoAxesColumn,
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
import { Customer } from './Chat';
import { Case } from './Case';
import { Analytics, Stats } from './Stats';
import {
  api,
  needsOps,
  reasons,
  langs,
  states,
  dateLabel,
  fmt,
  type Detail,
  type Inbox,
} from './data';
import '@fontsource-variable/inter';
import './styles.css';

const tabs = ['Inbox', 'Activity', 'Analytics'];
const icons = [Mail, Zap, ChartNoAxesColumn];
const issueIcons: Record<string, LucideIcon> = {
  CUSTOMER_NOT_REACHABLE: PhoneMissed,
  ADDRESS_ISSUE: MapPin,
  COD_NOT_READY: Banknote,
  FUTURE_DELIVERY_REQUESTED: CalendarClock,
  CUSTOMER_REFUSED: PackageX,
};
const blank = { brand: '', issue: '', lang: '', status: '' };

function App() {
  const [inbox, setInbox] = useState<Inbox>(),
    [detail, setDetail] = useState<Detail>();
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
  const seq = useRef(0);
  const dialog = useRef<HTMLDialogElement>(null);
  function report(e: unknown) {
    const msg = (e as Error).message;
    if (msg === 'login') {
      setLogin(true);
      setError(sessionStorage.getItem('ops') ? 'Check your operator token.' : '');
    } else setError(msg);
  }
  async function refresh() {
    const n = ++seq.current;
    try {
      const data = await api<Inbox>('ops');
      if (n === seq.current) {
        setInbox(data);
        setLogin(false);
        setError('');
      }
    } catch (e) {
      report(e);
    }
  }
  useEffect(() => {
    if (login) return;
    refresh();
    const t = setInterval(refresh, 3000);
    return () => clearInterval(t);
  }, [login]);
  useEffect(() => {
    if (popup) dialog.current?.showModal();
  }, [popup]);
  const rows = (inbox?.cases || []).filter((i) =>
    Object.entries(filters).every(
      ([key, value]) => !value || i[key as keyof typeof filters] === value,
    ),
  );
  const searched = rows.filter((i) =>
    (i.awb + ' ' + i.name + ' ' + i.brand).toLowerCase().includes(query.toLowerCase().trim()),
  );
  const groups = [
    searched,
    searched.filter(needsOps),
    searched.filter((i) => i.status === 'active'),
  ];
  const list = groups[tab];
  const current = list.find((i) => i.id === selected) ?? list[0];
  const id = current?.id;
  useEffect(() => {
    if (id && id !== selected) setSelected(id);
  }, [id, selected]);
  useEffect(() => {
    if (!id || section !== 0 || busy || login) return;
    let active = true;
    api<Detail>('ops/' + id)
      .then((c) => {
        if (active) setDetail(c);
      })
      .catch(report);
    return () => {
      active = false;
    };
  }, [id, section, busy, inbox, login]);
  function select(cid: string, created = false) {
    setNewCaseId(created ? cid : '');
    setSelected(cid);
    setMobile(true);
    setSection(0);
  }
  async function act(action: string, text = 'ok') {
    setBusy(true);
    try {
      const next = await api<Detail>('ops/' + id + '/' + action, { text });
      setDetail(next);
      setSelected(next.id);
      if ((tab === 2 && next.status !== 'active') || (tab === 1 && !needsOps(next))) setTab(0);
      await refresh();
    } catch (e) {
      report(e);
    } finally {
      setBusy(false);
    }
  }
  async function create(reason: string) {
    setBusy(true);
    try {
      const next = await api<{ id: string }>('ops', { reason });
      setFilters(blank);
      setQuery('');
      setTab(0);
      await refresh();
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
            setLogin(false);
          }}
        >
          <Package color="#e41f32" />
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
  if (!inbox) return <div className="login">{error || 'Loading rescue inbox…'}</div>;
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
        <div className="logo">
          <Package size={38} strokeWidth={1.7} />
          <div>
            Rescue<small>by Dellivery</small>
          </div>
        </div>
        {tabs.map((name, i) => {
          const Icon = icons[i];
          return (
            <button
              key={name}
              aria-label={name}
              className={section === i ? 'on' : ''}
              onClick={() => {
                setSection(i);
                setMobile(false);
              }}
            >
              <Icon size={20} />
              <span>{name}</span>
            </button>
          );
        })}
        <div className="mode">
          <i />
          {inbox.demo ? 'Simulator' : 'TMS live'}
        </div>
        {sessionStorage.getItem('ops') ? (
          <button
            className="avatar"
            title="Sign out"
            onClick={() => {
              sessionStorage.removeItem('ops');
              location.reload();
            }}
          >
            OP
          </button>
        ) : (
          <div className="avatar">OP</div>
        )}
      </nav>
      <main className={mobile && section === 0 ? 'mobile-open' : ''}>
        <div className="heading">
          <h1>{section ? tabs[section] : 'Rescue inbox'}</h1>
          <button onClick={() => setPopup('Filters')}>
            <Funnel size={17} />
            Filters{count ? ' (' + count + ')' : ''}
          </button>
          {inbox.demo && (
            <button className="dark" onClick={() => setPopup('New case')}>
              <Plus size={19} />
              New case
            </button>
          )}
        </div>
        {(error || inbox.warnings.length > 0) && (
          <div role="alert" className="warning">
            {error || 'Connection interrupted · retrying ' + inbox.warnings.join(', ')}
          </div>
        )}
        <Stats rows={rows} />
        {section === 0 ? (
          <div className="workspace surface">
            <section className="queue">
              <label className="search">
                <Search size={19} />
                <input
                  placeholder="Search shipments (AWB, name, brand)"
                  aria-label="Search shipments"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                />
              </label>
              <div className="tabs">
                {['All', 'Needs ops', 'Active'].map((s, i) => (
                  <button className={tab === i ? 'chosen' : ''} key={s} onClick={() => setTab(i)}>
                    {s} ({groups[i].length})
                  </button>
                ))}
              </div>
              <div className="list">
                {list.map((i) => (
                  <button
                    key={i.id}
                    className={'row ' + (i.id === id ? 'selected' : '')}
                    onClick={() => select(i.id)}
                  >
                    <span className={'initial tone' + (Number(i.awb.slice(-1)) % 6 || 0)}>
                      {i.name
                        .split(' ')
                        .map((a) => a[0])
                        .slice(0, 2)
                        .join('')}
                    </span>
                    <div>
                      <div>
                        <i className={i.status} title={states[i.status]} />
                        <b>{i.name}</b>
                        <small>{fmt(i.updated)}</small>
                      </div>
                      <span>
                        {i.brand} · {reasons[i.issue] || i.issue}
                      </span>
                    </div>
                  </button>
                ))}
                {!list.length && <p className="foot">No matching shipments</p>}
              </div>
            </section>
            {id && detail?.id === id ? (
              <Case
                key={id}
                focusReply={id === newCaseId}
                data={detail}
                inbox={inbox}
                act={act}
                busy={busy}
                back={() => setMobile(false)}
              />
            ) : (
              <div className="empty">
                {id ? 'Loading case…' : 'Select a shipment to view its conversation.'}
              </div>
            )}
          </div>
        ) : section === 1 ? (
          <section className="surface report">
            <h2>Latest shipment activity</h2>
            {rows.map((i) => (
              <button
                className="activity"
                key={i.id}
                onClick={() => {
                  setTab(0);
                  setQuery('');
                  select(i.id);
                }}
              >
                <small>
                  {dateLabel(i.updated)}, {fmt(i.updated)}
                </small>
                <b>{i.name}</b>
                <span>{i.last}</span>
                <ChevronRight size={17} />
              </button>
            ))}
            {!rows.length && <p>No matching activity</p>}
          </section>
        ) : (
          <Analytics rows={rows} />
        )}
      </main>
      <dialog ref={dialog} aria-labelledby="dialog-title" onClose={() => setPopup('')}>
        <header>
          <h2 id="dialog-title">{popup}</h2>
          <button aria-label="Close" onClick={() => dialog.current?.close()}>
            <X />
          </button>
        </header>
        {popup === 'Filters' ? (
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
  location.pathname === '/chat' ? <Customer /> : <App />,
);
