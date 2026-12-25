import { useEffect, useRef, useState } from 'react';
import { api, fmt, ReplyRejected, type Msg } from './data';

type Snapshot<T> = { key: string; data?: T; at?: number; error?: string; slow?: boolean };
type Versioned = { version?: number };
function newest<T>(current: T | undefined, incoming: T) {
  return ((current as Versioned)?.version ?? 0) > ((incoming as Versioned)?.version ?? 0)
    ? current!
    : incoming;
}

// One flight per resource. Navigation cancels obsolete reads. A mutation
// invalidates a concurrent read and queues exactly one follow-up refresh.
export function usePoll<T>(key: string, token?: string) {
  const [snapshot, setSnapshot] = useState<Snapshot<T>>({ key: '' });
  const trigger = useRef<() => void>(() => {});
  useEffect(() => {
    if (!key) {
      trigger.current = () => {};
      setSnapshot({ key: '' });
      return;
    }
    const controller = new AbortController();
    const { signal } = controller;
    // Memory only. Signing out or changing the resource drops this snapshot.
    const previous = key === 'ops' ? {} : undefined;
    let timer: number,
      running = false,
      queued = false;
    const run = async () => {
      clearTimeout(timer);
      if (running) {
        queued = true;
        return;
      }
      running = true;
      const slow = window.setTimeout(() => {
        if (!signal.aborted)
          setSnapshot((old) => ({ ...(old.key === key ? old : { key }), slow: true }));
      }, 3000);
      try {
        const data = await api<T>(key, undefined, token, signal, previous);
        if (!signal.aborted)
          setSnapshot((old) => ({
            key,
            data: newest(old.key === key ? old.data : undefined, data),
            at: Date.now() / 1000,
          }));
      } catch (e) {
        if (!signal.aborted)
          setSnapshot((old) => ({
            ...(old.key === key ? old : { key }),
            slow: false,
            error: (e as Error).message,
          }));
      } finally {
        clearTimeout(slow);
        running = false;
        if (!signal.aborted) timer = window.setTimeout(run, queued ? 0 : 3000);
        queued = false;
      }
    };
    trigger.current = run;
    void run();
    return () => {
      controller.abort();
      clearTimeout(timer);
      trigger.current = () => {};
    };
  }, [key, token]);
  function accept(data: T) {
    setSnapshot((old) =>
      old.key === key ? { key, data: newest(old.data, data), at: Date.now() / 1000 } : old,
    );
  }
  return {
    ...(snapshot.key === key ? snapshot : { key }),
    refresh: () => trigger.current(),
    accept,
  };
}

export function SyncStatus({ state }: { state: { at?: number; error?: string; slow?: boolean } }) {
  return (
    <span className={'sync ' + (state.error ? 'stale' : '')} role="status">
      {state.error ? 'Connection interrupted · retrying' : state.slow ? 'Syncing…' : null}
      {state.at && <span>Last sync {fmt(state.at)}</span>}
    </span>
  );
}

type Conversation = { version: number; messages: Msg[] };
type Pending = {
  text: string;
  label: string;
  client_id: string;
  expected_version: number;
  endpoint: string;
  failed?: string;
  rejected?: boolean;
};
type Queue = { drafts: Record<string, string>; pending?: Pending };
const empty: Queue = { drafts: {} };
export type Delivery = ReturnType<typeof useDelivery<Conversation>>;

// Keep drafts in memory, scoped by case and author. Never put transcripts in
// local storage. A late reply can update only its own case and message ID.
export function useDelivery<T extends Conversation>(
  key: string,
  value: T | undefined,
  accept: (data: T) => void,
  refresh: () => void,
  token?: string,
) {
  const [queues, setQueues] = useState<Record<string, Queue>>({});
  const queue = queues[key] ?? empty;
  const pending = queue.pending;
  const acknowledged = !!pending && value?.messages.some((m) => m.client_id === pending.client_id);
  function change(fn: (old: Queue) => Queue) {
    setQueues((all) => ({ ...all, [key]: fn(all[key] ?? empty) }));
  }
  function complete(id: string, failed?: string) {
    change((q) =>
      q.pending?.client_id === id
        ? { ...q, pending: failed ? { ...q.pending, failed } : undefined }
        : q,
    );
  }
  useEffect(() => {
    if (acknowledged && pending) complete(pending.client_id);
  }, [acknowledged, pending?.client_id, key]);
  async function dispatch(item: Pending, retry: boolean) {
    change((q) => ({ ...q, pending: { ...item, failed: undefined } }));
    const { text, client_id, expected_version, endpoint } = item;
    try {
      if (retry) {
        const stored = await api<T>(key, undefined, token);
        accept(stored);
        if (stored.messages.some((m) => m.client_id === client_id)) {
          complete(client_id);
          return;
        }
      }
      const next = await api<T>(endpoint, { text, client_id, expected_version }, token);
      accept(next);
      if (!next.messages.some((m) => m.client_id === client_id)) {
        complete(client_id, 'Conversation changed. Message was not saved.');
        return;
      }
      complete(client_id);
    } catch (e) {
      if (e instanceof ReplyRejected) {
        change((q) =>
          q.pending?.client_id !== client_id
            ? q
            : {
                ...q,
                pending: { ...item, failed: e.message, rejected: true },
              },
        );
        return;
      }
      const message = (e as Error).message;
      complete(
        client_id,
        message.includes('Conversation changed') || message.startsWith('Demo ')
          ? message
          : 'Delivery unconfirmed. Check and retry.',
      );
    } finally {
      refresh();
    }
  }
  function send(text: string, action = '', label = text) {
    if (!value || (pending && text.toUpperCase() !== 'STOP')) return;
    const endpoint = action ? key + '/' + action : key;
    void dispatch(
      { text, label, endpoint, client_id: crypto.randomUUID(), expected_version: value.version },
      false,
    );
  }
  return {
    pending: acknowledged ? undefined : pending,
    send,
    retry: () => {
      if (pending?.failed) void dispatch(pending, true);
    },
    edit: () => {
      if (pending?.rejected)
        change((q) => ({ drafts: { ...q.drafts, custom: pending.text, replyMode: 'custom' } }));
    },
    discard: () => {
      if (pending?.failed) complete(pending.client_id);
    },
    draft: (role: string) => queue.drafts[role] ?? '',
    write: (role: string, text: string) =>
      change((q) => ({ ...q, drafts: { ...q.drafts, [role]: text } })),
  };
}

export function DeliveryStatus({ delivery }: { delivery: Delivery }) {
  const item = delivery.pending;
  if (!item) return null;
  return (
    <div
      className={'delivery ' + (item.failed ? 'failure' : '')}
      role={item.failed ? 'alert' : 'status'}
    >
      <span>{item.label}</span>
      <small>{item.failed || 'Sending…'}</small>
      {item.failed && (
        <div>
          {item.rejected ? (
            <button onClick={delivery.edit}>Edit reply</button>
          ) : (
            !item.failed.includes('Conversation changed') && (
              <button onClick={delivery.retry}>Retry</button>
            )
          )}
          <button onClick={delivery.discard}>Dismiss</button>
        </div>
      )}
    </div>
  );
}
