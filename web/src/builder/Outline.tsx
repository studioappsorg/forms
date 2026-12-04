/**
 * Left panel: the form's details, its fields in order (select, or drag to reorder),
 * and the field types to add.
 */

import { useState } from 'preact/hooks';
import type { FieldType, FormDefinition } from '../api';
import { FIELD_TYPES, summary, typeInfo } from './model';

export type Selection = 'form' | 'design' | string;

interface Props {
  definition: FormDefinition;
  selection: Selection;
  onSelect: (selection: Selection) => void;
  onAdd: (type: FieldType) => void;
  onMove: (key: string, index: number) => void;
}

const GROUPS = ['Questions', 'Choices', 'Layout'] as const;

export function Outline({ definition, selection, onSelect, onAdd, onMove }: Props) {
  const [dragging, setDragging] = useState<string | null>(null);
  const [dropIndex, setDropIndex] = useState<number | null>(null);
  const fields = definition.fields;

  const drop = () => {
    if (dragging !== null && dropIndex !== null) {
      const from = fields.findIndex((f) => f.key === dragging);
      onMove(dragging, from < dropIndex ? dropIndex - 1 : dropIndex);
    }
    setDragging(null);
    setDropIndex(null);
  };

  return (
    <div class="outline">
      <div class="outline__group">
        <button type="button" class={`outline__item${selection === 'form' ? ' is-selected' : ''}`}
                onClick={() => onSelect('form')}>
          <span class="outline__icon">☰</span>
          <span><strong>Form details</strong><small>Title, introduction, after sending</small></span>
        </button>
        <button type="button" class={`outline__item${selection === 'design' ? ' is-selected' : ''}`}
                onClick={() => onSelect('design')}>
          <span class="outline__icon outline__icon--text">Aa</span>
          <span><strong>Look</strong><small>Colours, corners, font</small></span>
        </button>
      </div>

      <h2 class="panel-title">Fields</h2>
      <ol class="outline__list" onDragOver={(e) => e.preventDefault()} onDrop={drop}>
        {fields.map((field, index) => {
          const info = typeInfo(field.type);
          return (
            <li
              key={field.key}
              class={`${dropIndex === index ? 'drop-before ' : ''}${dropIndex === index + 1 && index === fields.length - 1 ? 'drop-after' : ''}`}
              draggable
              onDragStart={(e) => {
                setDragging(field.key);
                e.dataTransfer?.setData('text/plain', field.key);
              }}
              onDragOver={(e) => {
                e.preventDefault();
                const box = (e.currentTarget as HTMLElement).getBoundingClientRect();
                setDropIndex(e.clientY > box.top + box.height / 2 ? index + 1 : index);
              }}
              onDragEnd={() => {
                setDragging(null);
                setDropIndex(null);
              }}
            >
              <button
                type="button"
                class={`outline__item${selection === field.key ? ' is-selected' : ''}${dragging === field.key ? ' is-dragging' : ''}${field.type === 'page_break' ? ' outline__item--step' : ''}${field.show_if ? ' outline__item--conditional' : ''}`}
                onClick={() => onSelect(field.key)}
              >
                <span class="outline__icon" aria-hidden="true">{info.icon}</span>
                <span>
                  <strong>{info.label}</strong>
                  <small>{field.show_if ? `If ${field.show_if.field}: ${field.show_if.value} · ` : ''}{summary(field) || info.label}</small>
                </span>
              </button>
            </li>
          );
        })}
      </ol>
      {!fields.length && <p class="muted small">No fields yet. Add one below.</p>}

      <h2 class="panel-title">Add a field</h2>
      {GROUPS.map((group) => (
        <div key={group} class="library-group">
          <h3 class="library-group__title">{group}</h3>
          <div class="library">
            {FIELD_TYPES.filter((t) => t.group === group).map((t) => (
              <button key={t.type} type="button" class="tile" onClick={() => onAdd(t.type)}
                      title={`Add ${t.label.toLowerCase()} below the selected field`}>
                <span class="tile__icon" aria-hidden="true">{t.icon}</span>
                {t.label}
              </button>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}
