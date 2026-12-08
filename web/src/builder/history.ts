/** Undo and redo for the form being built. Typing is undone a burst at a time, not a letter. */

import { useCallback, useRef, useState } from 'preact/hooks';
import type { FormDefinition } from '../api';

const BURST_MS = 900;
const KEEP = 100;
type Change = FormDefinition | ((doc: FormDefinition) => FormDefinition);

/** Same questions in the same order: only their words or looks differ. */
const sameShape = (a: FormDefinition, b: FormDefinition): boolean =>
  a.fields.length === b.fields.length && a.fields.every((f, i) => f.key === b.fields[i]!.key);

export function useHistory(initial: FormDefinition) {
  const [state, setState] = useState<{ past: FormDefinition[]; now: FormDefinition; next: FormDefinition[] }>(
    { past: [], now: initial, next: [] });
  const last = useRef(0);

  const change = useCallback((to: Change) => {
    const at = Date.now();
    const burst = at - last.current < BURST_MS;
    last.current = at;
    setState((s) => {
      const doc = typeof to === 'function' ? to(s.now) : to;
      if (doc === s.now) return s;
      const past = burst && s.past.length && sameShape(doc, s.now) ? s.past : [...s.past, s.now].slice(-KEEP);
      return { past, now: doc, next: [] };
    });
  }, []);
  const undo = useCallback(() => {
    last.current = 0;
    setState((s) => (s.past.length ? { past: s.past.slice(0, -1), now: s.past.at(-1)!, next: [s.now, ...s.next] } : s));
  }, []);
  const redo = useCallback(() => {
    last.current = 0;
    setState((s) => (s.next.length ? { past: [...s.past, s.now], now: s.next[0]!, next: s.next.slice(1) } : s));
  }, []);
  return { definition: state.now, change, undo, redo, canUndo: state.past.length > 0, canRedo: state.next.length > 0 };
}
