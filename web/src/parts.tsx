/** A row of small tabs, for parts of a panel. */

import type { ComponentChildren } from 'preact';

export function PartTabs<T extends string>({ label, parts, at, onPart }: { label: string; parts: Array<[T, ComponentChildren]>; at: T; onPart: (part: T) => void }) {
  return (
    <div class="part-tabs" role="group" aria-label={label}>
      {parts.map(([key, name]) => (
        <button key={key} type="button" class={key === at ? 'is-active' : ''} aria-pressed={key === at} onClick={() => onPart(key)}>{name}</button>
      ))}
    </div>
  );
}
