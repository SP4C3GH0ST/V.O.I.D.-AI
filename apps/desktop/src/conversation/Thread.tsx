import { ArrowDown } from "lucide-react";
import { useCallback, useLayoutEffect, useRef, useState, type ReactNode } from "react";

const NEAR_BOTTOM_PX = 48;

interface Props {
  /** One Thread per conversation: the parent keys it, so each chat has its own scroll state. */
  positions: Map<string, number>;
  id: string;
  /** Changes when the owner sends something, which always returns to the newest message. */
  sends: number;
  children: ReactNode;
}

/** Follows new output only while the reader is at the bottom; scrolling up stops the following at once. */
export function Thread({ positions, id, sends, children }: Props) {
  const scroller = useRef<HTMLDivElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const following = useRef(!positions.has(id));
  const lastTop = useRef(0);
  const [away, setAway] = useState(positions.has(id));

  const follow = useCallback((on: boolean) => {
    following.current = on;
    setAway(!on);
  }, []);

  const toBottom = useCallback(() => {
    const el = scroller.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, []);

  useLayoutEffect(() => {
    const el = scroller.current;
    const inner = content.current;
    if (!el || !inner) return;
    let restore = positions.get(id);
    const observer = new ResizeObserver(() => {
      if (el.clientHeight === 0) {
        // Another screen is showing and the browser has dropped the scroll offset; put it back on return.
        restore = positions.get(id);
        return;
      }
      if (restore !== undefined) {
        // History may still be loading; keep trying until the saved position exists.
        el.scrollTop = restore;
        if (Math.abs(el.scrollTop - restore) < 2) restore = undefined;
      } else if (following.current) {
        toBottom();
      }
    });
    observer.observe(inner);
    observer.observe(el);
    return () => observer.disconnect();
  }, [id, positions, toBottom]);

  useLayoutEffect(() => {
    if (sends === 0) return;
    follow(true);
    toBottom();
  }, [sends, follow, toBottom]);

  const onScroll = () => {
    const el = scroller.current;
    if (!el || el.clientHeight === 0) return;
    const gap = el.scrollHeight - el.clientHeight - el.scrollTop;
    if (gap < 2 || (gap < NEAR_BOTTOM_PX && el.scrollTop > lastTop.current)) follow(true);
    else if (el.scrollTop < lastTop.current - 1) follow(false);
    lastTop.current = el.scrollTop;
    if (following.current) positions.delete(id);
    else positions.set(id, el.scrollTop);
  };

  return (
    <div className="thread">
      <div
        ref={scroller}
        className="messages"
        role="log"
        aria-label="Messages"
        tabIndex={0}
        onScroll={onScroll}
        onWheel={(e) => {
          const el = scroller.current;
          if (e.deltaY < 0 && el && el.scrollTop > 0) follow(false);
        }}
      >
        <div ref={content} className="column">
          {children}
        </div>
      </div>
      {away && (
        <button
          type="button"
          className="jump"
          onClick={() => {
            follow(true);
            positions.delete(id);
            toBottom();
          }}
        >
          <ArrowDown size={15} aria-hidden /> Latest
        </button>
      )}
    </div>
  );
}
