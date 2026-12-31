import { useSyncExternalStore } from "react";

/** A value that several parts of the window share. Components that use it redraw only when it changes. */
export interface Store<T> {
  get(): T;
  set(next: T | ((current: T) => T)): void;
  subscribe(fn: () => void): () => void;
}

export function createStore<T>(initial: T): Store<T> {
  let value = initial;
  const listeners = new Set<() => void>();
  return {
    get: () => value,
    set: (next) => {
      const made = typeof next === "function" ? (next as (current: T) => T)(value) : next;
      if (Object.is(made, value)) return;
      value = made;
      for (const fn of [...listeners]) fn();
    },
    subscribe: (fn) => {
      listeners.add(fn);
      return () => {
        listeners.delete(fn);
      };
    },
  };
}

export function useStore<T>(store: Store<T>): T {
  return useSyncExternalStore(store.subscribe, store.get);
}

/** What was read or cleared, remembered on this PC. Old entries fall out so it never grows without end. */
export interface IdStore extends Store<ReadonlySet<string>> {
  add(ids: readonly string[]): void;
}

const KEEP_IDS = 600;

export function createIdStore(key: string): IdStore {
  const load = (): ReadonlySet<string> => {
    try {
      const raw = JSON.parse(localStorage.getItem(key) ?? "[]") as unknown;
      return new Set(Array.isArray(raw) ? raw.filter((x): x is string => typeof x === "string") : []);
    } catch {
      return new Set();
    }
  };
  const store = createStore<ReadonlySet<string>>(load());
  return {
    ...store,
    add: (ids) => {
      const known = store.get();
      const fresh = ids.filter((id) => !known.has(id));
      if (fresh.length === 0) return;
      const next = [...known, ...fresh].slice(-KEEP_IDS);
      store.set(new Set(next));
      try {
        localStorage.setItem(key, JSON.stringify(next));
      } catch {
        // A full or private storage only means it is asked again next time.
      }
    },
  };
}
