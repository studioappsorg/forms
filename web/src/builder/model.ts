/** Changing a form's definition in the builder. Every function returns a new definition. */

import type { FieldType, FormDefinition, FormField } from '../api';

export interface FieldTypeInfo {
  type: FieldType;
  label: string;
  icon: string;
  group: 'Questions' | 'Choices' | 'Words and layout';
}

export const FIELD_TYPES: FieldTypeInfo[] = [
  { type: 'short_text', label: 'Short answer', icon: 'Aa', group: 'Questions' },
  { type: 'long_text', label: 'Long answer', icon: '¶', group: 'Questions' },
  { type: 'email', label: 'Email', icon: '@', group: 'Questions' },
  { type: 'phone', label: 'Phone', icon: '☎', group: 'Questions' },
  { type: 'number', label: 'Number', icon: '#', group: 'Questions' },
  { type: 'date', label: 'Date', icon: '▦', group: 'Questions' },
  { type: 'file', label: 'Attach a file', icon: '⇪', group: 'Questions' },
  { type: 'single_choice', label: 'Choose one', icon: '◉', group: 'Choices' },
  { type: 'multiple_choice', label: 'Choose any', icon: '☑', group: 'Choices' },
  { type: 'yes_no', label: 'Yes / no', icon: '⇄', group: 'Choices' },
  { type: 'consent', label: 'Tick to agree', icon: '✓', group: 'Choices' },
  { type: 'hidden', label: 'Hidden answer', icon: '◌', group: 'Words and layout' },
  { type: 'heading', label: 'Heading', icon: 'H', group: 'Words and layout' },
  { type: 'paragraph', label: 'Words', icon: '≡', group: 'Words and layout' },
  { type: 'divider', label: 'Line', icon: '—', group: 'Words and layout' },
  { type: 'page_break', label: 'New step', icon: '⤓', group: 'Words and layout' },
];

export const typeInfo = (type: FieldType): FieldTypeInfo => FIELD_TYPES.find((t) => t.type === type) ?? FIELD_TYPES[0]!;

export const isLayout = (type: FieldType) =>
  type === 'heading' || type === 'paragraph' || type === 'divider' || type === 'page_break';
/** Questions whose answer can decide whether a later one is shown. */
export const decides = (type: FieldType) =>
  type === 'single_choice' || type === 'multiple_choice' || type === 'yes_no' || type === 'consent';
export const isChoice = (type: FieldType) => type === 'single_choice' || type === 'multiple_choice';

const STARTING_LABELS: Partial<Record<FieldType, string>> = {
  short_text: 'Your answer', long_text: 'Tell us more', email: 'Email', phone: 'Phone', number: 'How many?',
  date: 'Date', single_choice: 'Choose one', multiple_choice: 'Choose any', yes_no: 'Yes or no?',
  hidden: 'Source', heading: 'A new section', file: 'Attach a file', page_break: 'Next step',
};

/** A key no other field uses, made from `wanted` (the same rule as the server). */
export function uniqueKey(definition: FormDefinition, wanted: string, except?: string): string {
  let base = wanted.toLowerCase().replace(/[^a-z0-9_]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 36) || 'field';
  if (!/^[a-z]/.test(base)) base = `f_${base}`.slice(0, 36);
  const taken = new Set(definition.fields.map((f) => f.key).filter((k) => k !== except));
  let key = base;
  for (let n = 2; taken.has(key); n++) key = `${base}_${n}`;
  return key;
}

export function newField(definition: FormDefinition, type: FieldType): FormField {
  const label = STARTING_LABELS[type] ?? '';
  return {
    key: uniqueKey(definition, isLayout(type) ? type : label || type),
    type,
    label,
    help: '',
    placeholder: '',
    required: false,
    width: 'full',
    max_length: null,
    min: null,
    max: null,
    step: null,
    min_date: null,
    max_date: null,
    options: isChoice(type) ? ['Option 1', 'Option 2'] : [],
    display: 'radio',
    text: type === 'consent' ? 'I agree to be contacted about my enquiry.' : type === 'paragraph' ? 'Some words to explain the next questions.' : '',
    default: '',
    contact: '',
    accept: ['images', 'pdf', 'documents'],
    max_files: 1,
    max_size_mb: 10,
    show_if: null,
  };
}

export function insertAfter(definition: FormDefinition, field: FormField, after: string | null): FormDefinition {
  const fields = [...definition.fields];
  const index = after === null ? -1 : fields.findIndex((f) => f.key === after);
  fields.splice(index === -1 ? fields.length : index + 1, 0, field);
  return { ...definition, fields };
}

export function moveTo(definition: FormDefinition, key: string, index: number): FormDefinition {
  const fields = [...definition.fields];
  const from = fields.findIndex((f) => f.key === key);
  if (from === -1) return definition;
  const [field] = fields.splice(from, 1);
  fields.splice(Math.max(0, Math.min(index, fields.length)), 0, field!);
  return { ...definition, fields };
}

export function remove(definition: FormDefinition, key: string): FormDefinition {
  // Questions that depended on it are shown always from now on.
  return {
    ...definition,
    fields: definition.fields.filter((f) => f.key !== key).map((f) => (f.show_if?.field === key ? { ...f, show_if: null } : f)),
  };
}

export function duplicate(definition: FormDefinition, key: string): [FormDefinition, string] {
  const source = definition.fields.find((f) => f.key === key);
  if (!source) return [definition, key];
  const copy = { ...source, key: uniqueKey(definition, source.key), contact: '' as const };
  return [insertAfter(definition, copy, key), copy.key];
}

export function update(definition: FormDefinition, key: string, change: Partial<FormField>): FormDefinition {
  const renamed = change.key && change.key !== key ? change.key : null;
  return {
    ...definition,
    fields: definition.fields.map((f) => {
      if (f.key === key) return { ...f, ...change };
      // A renamed question keeps the questions that depend on it.
      if (renamed && f.show_if?.field === key) return { ...f, show_if: { ...f.show_if, field: renamed } };
      return f;
    }),
  };
}

/** A line under a field's name in the outline. */
export function summary(field: FormField): string {
  if (field.type === 'paragraph') return field.text.split('\n')[0] ?? '';
  if (field.type === 'consent') return field.text || field.label;
  if (field.type === 'divider') return '';
  if (field.type === 'page_break') return field.label || 'A new step starts here';
  return [field.label || field.key, field.required ? 'required' : ''].filter(Boolean).join(' · ');
}
