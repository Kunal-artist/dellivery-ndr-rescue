import { useEffect, useRef, useState, type PointerEvent, type ReactNode } from 'react';
import { GripVertical, ArrowLeft, ArrowRight, RotateCcw } from 'lucide-react';

const panels = ['queue', 'conversation', 'timeline'] as const;
type Panel = (typeof panels)[number];
const labels = { queue: 'Shipments', conversation: 'Conversation', timeline: 'Shipment timeline' };
const min = { queue: 220, conversation: 316, timeline: 216 };
type Layout = { order: Panel[]; widths: Record<Panel, number> };
const original: Layout = {
  order: [...panels],
  widths: { queue: 30, conversation: 43, timeline: 27 },
};
const storageKey = 'rescue.desk.layout.v1';

function readLayout(): Layout {
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey) ?? 'null');
    if (
      Array.isArray(saved?.order) &&
      saved.order.length === panels.length &&
      panels.every(
        (key) =>
          saved.order.includes(key) &&
          Number.isFinite(saved.widths?.[key]) &&
          saved.widths[key] > 0 &&
          saved.widths[key] <= 100,
      )
    )
      return saved;
  } catch {
    /* Storage is optional in private windows. */
  }
  return original;
}

type Gesture = {
  pointer: number;
  from: number;
  start: number;
  widths: number[];
  kind: 'move' | 'size';
};
function sizes(layout: Layout, widths: number[], index: number, delta: number) {
  const left = layout.order[index],
    right = layout.order[index + 1];
  const change = Math.min(
    widths[index + 1] - min[right],
    Math.max(min[left] - widths[index], delta),
  );
  const total = widths.reduce((a, b) => a + b, 0);
  const next = { ...layout.widths };
  layout.order.forEach((key, i) => {
    const add = i === index ? change : i === index + 1 ? -change : 0;
    next[key] = (100 * (widths[i] + add)) / total;
  });
  return next;
}

export function Workspace({ queue, conversation, timeline }: Record<Panel, ReactNode>) {
  const content = { queue, conversation, timeline };
  const root = useRef<HTMLDivElement>(null);
  const [layout, setLayout] = useState(readLayout);
  const [gesture, setGesture] = useState<Gesture | null>(null);
  const [pointer, setPointer] = useState({ x: 0, y: 0 });
  const [menu, setMenu] = useState<Panel | null>(null);
  const [notice, setNotice] = useState('');
  const [measured, setMeasured] = useState<number[]>([]);
  const { order } = layout;
  const measure = () =>
    Array.from(root.current!.children, (el) => el.getBoundingClientRect().width);
  useEffect(() => {
    const observer = new ResizeObserver(() => setMeasured(measure()));
    for (const el of root.current!.children) observer.observe(el);
    setMeasured(measure());
    return () => observer.disconnect();
  }, [order]);
  useEffect(() => {
    if (!gesture && !menu) return;
    function cancel() {
      setGesture(null);
      setMenu(null);
    }
    function key(e: KeyboardEvent) {
      if (e.key === 'Escape') cancel();
    }
    window.addEventListener('keydown', key);
    window.addEventListener('blur', cancel);
    window.addEventListener('resize', cancel);
    return () => {
      window.removeEventListener('keydown', key);
      window.removeEventListener('blur', cancel);
      window.removeEventListener('resize', cancel);
    };
  }, [gesture, menu]);
  function save(next: Layout, message: string) {
    setLayout(next);
    setNotice(message);
    setMenu(null);
    try {
      localStorage.setItem(storageKey, JSON.stringify(next));
    } catch {
      /* Keep the layout for this tab. */
    }
  }
  function reset() {
    save(original, 'Panel layout reset');
  }
  function move(from: number, to: number) {
    if (to < 0 || to >= order.length || from === to) return;
    const next = [...order];
    const [panel] = next.splice(from, 1);
    next.splice(to, 0, panel);
    save({ ...layout, order: next }, labels[panel] + ' moved to position ' + (to + 1));
  }
  function resize(index: number, delta: number, widths = measure()) {
    const next = sizes(layout, widths, index, delta);
    save(
      { order, widths: next },
      labels[order[index]] + ' width ' + Math.round(next[order[index]]) + ' percent',
    );
  }
  function begin(e: PointerEvent, kind: Gesture['kind'], from: number) {
    if (gesture || !e.isPrimary || e.button !== 0) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    setGesture({ kind, from, start: e.clientX, widths: measure(), pointer: e.pointerId });
    setPointer({ x: e.clientX, y: e.clientY });
  }
  function destination(x: number) {
    const i = Array.from(root.current!.children).findIndex(
      (el) => x < el.getBoundingClientRect().right,
    );
    return i < 0 ? order.length - 1 : i;
  }
  const dragging = gesture?.kind === 'move' && Math.abs(pointer.x - gesture.start) > 4;
  const widths =
    gesture?.kind === 'size'
      ? sizes(layout, gesture.widths, gesture.from, pointer.x - gesture.start)
      : layout.widths;
  const target = dragging ? destination(pointer.x) : -1;
  function finish(e: PointerEvent) {
    if (!gesture || gesture.pointer !== e.pointerId) return;
    const delta = e.clientX - gesture.start;
    if (gesture.kind === 'size') {
      if (delta) resize(gesture.from, delta, gesture.widths);
    } else if (Math.abs(delta) > 4) {
      move(gesture.from, destination(e.clientX));
      setMenu(null);
    } else setMenu(menu === order[gesture.from] ? null : order[gesture.from]);
    setGesture(null);
  }
  return (
    <>
      <div
        ref={root}
        className="workspace"
        data-action={gesture?.kind}
        style={{
          gridTemplateColumns: order
            .map((k) => 'minmax(' + min[k] + 'px, ' + widths[k] + 'fr)')
            .join(' '),
        }}
        onPointerMove={(e) => {
          if (gesture?.pointer === e.pointerId) setPointer({ x: e.clientX, y: e.clientY });
        }}
        onPointerUp={finish}
        onLostPointerCapture={(e) => {
          if (gesture?.pointer === e.pointerId) setGesture(null);
        }}
        onPointerCancel={() => setGesture(null)}
      >
        {order.map((panel, i) => {
          const title = labels[panel];
          const right = order[i + 1];
          const width = measured[i] || min[panel];
          return (
            <div
              className={'pane pane-' + panel + (target === i ? ' drop-target' : '')}
              key={panel}
              data-panel={panel}
              id={'panel-' + panel}
            >
              <div
                className="handle"
                onBlur={(e) => {
                  if (!e.currentTarget.contains(e.relatedTarget)) setMenu(null);
                }}
              >
                <button
                  className="grip"
                  aria-expanded={menu === panel}
                  aria-label={'Move ' + title + ' panel'}
                  title={'Drag to move ' + title + ' · Click for layout options'}
                  onPointerDown={(e) => begin(e, 'move', i)}
                  onClick={(e) => {
                    if (e.detail === 0) setMenu(menu === panel ? null : panel);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
                      e.preventDefault();
                      move(i, i + (e.key === 'ArrowLeft' ? -1 : 1));
                    }
                  }}
                >
                  <GripVertical size={17} />
                </button>
                {menu === panel && (
                  <div className="layout-options" role="group" aria-label={title + ' layout'}>
                    <button disabled={!i} onClick={() => move(i, i - 1)}>
                      <ArrowLeft size={15} />
                      Move left
                    </button>
                    <button disabled={!right} onClick={() => move(i, i + 1)}>
                      <ArrowRight size={15} />
                      Move right
                    </button>
                    <button onClick={reset}>
                      <RotateCcw size={15} />
                      Reset layout
                    </button>
                  </div>
                )}
              </div>
              {content[panel]}
              {right && (
                <div
                  className="split"
                  role="separator"
                  tabIndex={0}
                  aria-orientation="vertical"
                  aria-controls={'panel-' + panel}
                  aria-label={'Resize ' + title + ' and ' + labels[right]}
                  aria-valuemin={min[panel]}
                  aria-valuemax={Math.round(
                    width + Math.max(0, (measured[i + 1] || 0) - min[right]),
                  )}
                  aria-valuenow={Math.round(width)}
                  aria-valuetext={Math.round(width) + ' pixels'}
                  title="Drag to resize · Double-click to reset"
                  onPointerDown={(e) => begin(e, 'size', i)}
                  onDoubleClick={reset}
                  onKeyDown={(e) => {
                    const delta = (
                      { ArrowLeft: -16, ArrowRight: 16, Home: -Infinity, End: Infinity } as Record<
                        string,
                        number
                      >
                    )[e.key];
                    if (delta !== undefined) {
                      e.preventDefault();
                      resize(i, delta);
                    }
                  }}
                />
              )}
            </div>
          );
        })}
      </div>
      {dragging && (
        <div className="drag-label" style={{ left: pointer.x, top: pointer.y }}>
          <GripVertical size={16} />
          {labels[order[gesture.from]]}
        </div>
      )}
      <span className="sr-only" role="status">
        {notice}
      </span>
    </>
  );
}
