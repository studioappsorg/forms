/**
 * Left panel: the questions to add, and the form's questions in order. Two columns of big buttons;
 * a long form's order comes a page at a time.
 */

import { useEffect, useLayoutEffect, useRef, useState } from 'preact/hooks';
import type { FieldType, FormDefinition } from '../api';
import { FIELD_TYPES, summary, typeInfo } from './model';

const GROUPS = ['Questions', 'Choices', 'Words and layout'] as const;

export function AddFields({ onAdd }: { onAdd: (type: FieldType) => void }) {
  return (
    <div class="blocks">
      {GROUPS.map((group) => (
        <section key={group}>
          <h3 class="blocks__title">{group}</h3>
          <div class="blocks__grid">
            {FIELD_TYPES.filter((t) => t.group === group).map((t) => (
              <button key={t.type} type="button" class="block-tile" onClick={() => onAdd(t.type)} title={`Add “${t.label}” to your form`}>
                <span class="block-tile__icon" aria-hidden="true">{t.icon}</span>
                <span>{t.label}</span>
              </button>
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}

const ROW = 40;

export function FieldOrder({ definition, selected, onSelect, onMove, onDuplicate, onDelete }: {
  definition: FormDefinition;
  selected: string | null;
  onSelect: (key: string) => void;
  onMove: (key: string, index: number) => void;
  onDuplicate: (key: string) => void;
  onDelete: (key: string) => void;
}) {
  const [dragging, setDragging] = useState<string | null>(null);
  const [dropIndex, setDropIndex] = useState<number | null>(null);
  const [page, setPage] = useState(0);
  const [fits, setFits] = useState(10);
  const room = useRef<HTMLDivElement>(null);
  const { fields } = definition;

  useLayoutEffect(() => {
    const box = room.current;
    if (!box) return;
    const measure = () => setFits(Math.max(4, Math.floor(box.clientHeight / ROW)));
    const watch = new ResizeObserver(measure);
    watch.observe(box);
    measure();
    return () => watch.disconnect();
  }, []);
  const pages = Math.max(1, Math.ceil(fields.length / fits));
  const at = Math.min(page, pages - 1);
  const index = fields.findIndex((f) => f.key === selected);
  useEffect(() => {
    if (index >= 0) setPage(Math.floor(index / fits));
  }, [index, fits]);

  const drop = () => {
    if (dragging !== null && dropIndex !== null) {
      const from = fields.findIndex((f) => f.key === dragging);
      onMove(dragging, from < dropIndex ? dropIndex - 1 : dropIndex);
    }
    setDragging(null);
    setDropIndex(null);
  };

  return (
    <div class="order">
      <div class="order__room" ref={room}>
        <ol class="outline__list" onDragOver={(e) => e.preventDefault()} onDrop={drop}>
          {fields.slice(at * fits, (at + 1) * fits).map((field, n) => {
            const i = at * fits + n;
            const info = typeInfo(field.type);
            const words = summary(field);
            return (
              <li
                key={field.key}
                class={dropIndex === i ? 'drop-before' : dropIndex === i + 1 && i === fields.length - 1 ? 'drop-after' : ''}
                draggable
                onDragStart={(e) => {
                  setDragging(field.key);
                  e.dataTransfer?.setData('text/plain', field.key);
                }}
                onDragOver={(e) => {
                  e.preventDefault();
                  const box = (e.currentTarget as HTMLElement).getBoundingClientRect();
                  setDropIndex(e.clientY > box.top + box.height / 2 ? i + 1 : i);
                }}
                onDragEnd={() => {
                  setDragging(null);
                  setDropIndex(null);
                }}
              >
                <button type="button" aria-pressed={selected === field.key} onClick={() => onSelect(field.key)} title={info.label}
                        class={`order__item${selected === field.key ? ' is-selected' : ''}${dragging === field.key ? ' is-dragging' : ''}${field.show_if ? ' order__item--under' : ''}`}>
                  <span class="order__icon" aria-hidden="true">{info.icon}</span>
                  <span class="order__name"><strong>{words || info.label}</strong></span>
                </button>
              </li>
            );
          })}
        </ol>
        {!fields.length && <p class="muted small">Nothing here yet. Choose Add.</p>}
      </div>
      {pages > 1 && (
        <div class="order__pager">
          <button type="button" class="btn" disabled={at === 0} onClick={() => setPage(at - 1)}>Back</button>
          <span class="muted small">{at + 1} of {pages}</span>
          <button type="button" class="btn" disabled={at === pages - 1} onClick={() => setPage(at + 1)}>Next</button>
        </div>
      )}
      <div class="order__actions">
        <button type="button" class="btn" disabled={index <= 0} onClick={() => onMove(selected!, index - 1)}>↑ Up</button>
        <button type="button" class="btn" disabled={index < 0 || index === fields.length - 1} onClick={() => onMove(selected!, index + 1)}>↓ Down</button>
        <button type="button" class="btn" disabled={index < 0} onClick={() => onDuplicate(selected!)}>Copy</button>
        <button type="button" class="btn btn--danger" disabled={index < 0} onClick={() => onDelete(selected!)}>Delete</button>
      </div>
    </div>
  );
}
