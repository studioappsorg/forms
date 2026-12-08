/** Right panel: settings for the selected field, or for the form as a whole. */

import { useState } from 'preact/hooks';
import type { ContactRole, FileKind, FormDefinition, FormField, Theme } from '../api';
import { Button, Checkbox, Field, Select, TextArea } from '../ui';
import { PartTabs } from '../parts';
import { decides, isChoice, isLayout, typeInfo } from './model';

const CONTACT_ROLES: Array<[ContactRole, string, FormField['type'][]]> = [
  ['', 'Nothing special', []],
  ['name', 'Full name', ['short_text', 'hidden']],
  ['first_name', 'First name', ['short_text', 'hidden']],
  ['last_name', 'Last name', ['short_text', 'hidden']],
  ['email', 'Email address', ['email', 'hidden']],
  ['phone', 'Phone number', ['phone', 'short_text', 'hidden']],
  ['company', 'Business name', ['short_text', 'hidden']],
  ['source', 'Where they came from', ['hidden', 'short_text', 'single_choice']],
];

const num = (value: number | null) => (value === null ? '' : String(value));
const toNum = (value: string) => (value.trim() === '' || Number.isNaN(Number(value)) ? null : Number(value));

interface FieldProps {
  field: FormField;
  definition: FormDefinition;
  onChange: (change: Partial<FormField>) => void;
  onRename: (key: string) => void;
}

type Part = 'question' | 'limits' | 'more';
const LIMITED: FormField['type'][] = ['short_text', 'long_text', 'number', 'date', 'file'];

/** The selected question: what it asks, what's allowed, and the rest, a short tab each. */
export function FieldInspector({ field, definition, onChange, onRename }: FieldProps) {
  const [chosen, setPart] = useState<Part>('question');
  const info = typeInfo(field.type);
  const t = field.type;
  const roles = CONTACT_ROLES.filter(([role, , types]) => role === '' || types.includes(t));
  const isInput = !isLayout(t);
  const parts: Array<[Part, string]> = [['question', isInput ? 'Question' : 'Words']];
  if (LIMITED.includes(t)) parts.push(['limits', t === 'file' ? 'Files' : 'Limits']);
  if (t !== 'page_break') parts.push(['more', 'More']);
  const part = parts.some(([key]) => key === chosen) ? chosen : 'question';

  return (
    <div class="inspector">
      <h2 class="inspector__title"><span aria-hidden="true">{info.icon}</span> {info.label}</h2>
      {parts.length > 1 && <PartTabs label="Parts of this question" parts={parts} at={part} onPart={setPart} />}

      {part === 'question' && (
        <div class="form">
          {t === 'heading' && <Field label="Heading" value={field.label} onValue={(label) => onChange({ label })} />}
          {t === 'paragraph' && (
            <TextArea label="Words" value={field.text} rows={6} onValue={(text) => onChange({ text })}
                      hint="**bold**, *italic*, [link](https://…)" />
          )}
          {t === 'divider' && <p class="muted small">A line between parts of the form.</p>}
          {t === 'page_break' && (
            <>
              <Field label="Step title" value={field.label} onValue={(label) => onChange({ label })}
                     hint="Shown at the top of the step, e.g. “About the job”." />
              <p class="muted small">Everything below this, up to the next step, is one step. People see how far they've got, with Next and Back buttons.</p>
            </>
          )}
          {isInput && t !== 'consent' && (
            <Field label={t === 'hidden' ? 'Name (for you)' : 'Question'} value={field.label} onValue={(label) => onChange({ label })} />
          )}
          {t === 'consent' && (
            <TextArea label="What they agree to" value={field.text} rows={3} onValue={(text) => onChange({ text })}
                      hint="For a link: [privacy policy](https://…)" />
          )}
          {isChoice(t) && <OptionsEditor options={field.options} onOptions={(options) => onChange({ options })} />}
          {t === 'single_choice' && (
            <Select label="Show as" value={field.display} onValue={(display) => onChange({ display: display as FormField['display'] })}
                    options={[['radio', 'Buttons (all visible)'], ['dropdown', 'A dropdown list']]} />
          )}
          {isInput && t !== 'hidden' && (
            <Field label="Help under it" value={field.help} onValue={(help) => onChange({ help })} />
          )}
          {t === 'hidden' && (
            <Field label="Value" value={field.default} onValue={(value) => onChange({ default: value })}
                   hint={`Sent with every answer. The page address can set it instead: ?${field.key}=newsletter`} />
          )}
          {isInput && t !== 'hidden' && (
            <Checkbox label={t === 'consent' ? 'They must tick it' : 'They must answer this'} checked={field.required} onChecked={(required) => onChange({ required })} />
          )}
          {isInput && t !== 'hidden' && t !== 'consent' && (
            <Checkbox label="Half width" checked={field.width === 'half'} onChecked={(half) => onChange({ width: half ? 'half' : 'full' })}
                      hint="Two in a row sit side by side." />
          )}
        </div>
      )}

      {part === 'limits' && (
        <div class="form">
          {(t === 'short_text' || t === 'long_text') && (
            <Field label="Most letters" type="number" value={num(field.max_length)}
                   onValue={(v) => onChange({ max_length: toNum(v) })} hint="Leave empty for no limit." />
          )}
          {t === 'number' && (
            <>
              <div class="form-grid">
                <Field label="Smallest" type="number" value={num(field.min)} onValue={(v) => onChange({ min: toNum(v) })} />
                <Field label="Largest" type="number" value={num(field.max)} onValue={(v) => onChange({ max: toNum(v) })} />
              </div>
              <Field label="Goes up by" type="number" value={num(field.step)} onValue={(v) => onChange({ step: toNum(v) })} hint="1 for whole numbers." />
            </>
          )}
          {t === 'date' && (
            <div class="form-grid">
              <label class="field">
                <span>Earliest</span>
                <input type="date" value={field.min_date ?? ''} onInput={(e) => onChange({ min_date: e.currentTarget.value || null })} />
              </label>
              <label class="field">
                <span>Latest</span>
                <input type="date" value={field.max_date ?? ''} onInput={(e) => onChange({ max_date: e.currentTarget.value || null })} />
              </label>
            </div>
          )}
          {t === 'file' && (
            <>
              <div class="field">
                <span>What can be attached</span>
                {FILE_KINDS.map(([kind, label]) => (
                  <Checkbox key={kind} label={label} checked={field.accept.includes(kind)}
                            onChecked={(on) => onChange({ accept: on ? [...field.accept, kind] : field.accept.filter((k) => k !== kind) })} />
                ))}
              </div>
              <div class="form-grid">
                <Field label="Most files" type="number" value={String(field.max_files)}
                       onValue={(v) => onChange({ max_files: Math.min(5, Math.max(1, Number(v) || 1)) })} />
                <Field label="Largest file (MB)" type="number" value={String(field.max_size_mb)}
                       onValue={(v) => onChange({ max_size_mb: Math.min(25, Math.max(1, Number(v) || 10)) })} />
              </div>
              <p class="muted small">Only people who log in to Forms can open them.</p>
            </>
          )}
        </div>
      )}

      {part === 'more' && (
        <div class="form">
          {(['short_text', 'long_text', 'email', 'phone', 'number'].includes(t) || (t === 'single_choice' && field.display === 'dropdown')) && (
            <Field label="Faint example in the box" value={field.placeholder} onValue={(placeholder) => onChange({ placeholder })} />
          )}
          {roles.length > 1 && (
            <Select label="This answer is their…" value={field.contact}
                    onValue={(contact) => onChange({ contact: contact as ContactRole })}
                    options={roles.map(([role, label]) => [role, label])}
                    hint="So Forms knows who sent it, and where to reply." />
          )}
          {t !== 'hidden' && <ConditionEditor field={field} definition={definition} onChange={(show_if) => onChange({ show_if })} />}
          <KeyEditor field={field} definition={definition} onRename={onRename} />
        </div>
      )}
    </div>
  );
}

const FILE_KINDS: Array<[FileKind, string]> = [
  ['images', 'Photos and images'],
  ['pdf', 'PDFs'],
  ['documents', 'Documents and spreadsheets'],
  ['any', 'Any kind of file'],
];

/** "Only show this when…": an earlier choice, yes/no or tick box decides. */
function ConditionEditor({ field, definition, onChange }: {
  field: FormField; definition: FormDefinition; onChange: (rule: FormField['show_if']) => void;
}) {
  const earlier = definition.fields.slice(0, definition.fields.findIndex((f) => f.key === field.key)).filter((f) => decides(f.type));
  const rule = field.show_if;
  const source = rule ? definition.fields.find((f) => f.key === rule.field) : undefined;
  const values = (f: FormField | undefined): Array<[string, string]> =>
    !f ? [] : f.type === 'yes_no' ? [['Yes', 'Yes'], ['No', 'No']] : f.type === 'consent' ? [['yes', 'it is ticked']]
      : f.options.map((o) => [o, o]);
  if (!earlier.length && !rule) {
    return <p class="hint">To show this only after a particular answer, add a choice, yes/no or tick box above it.</p>;
  }
  return (
    <div class="inset">
      <Checkbox label="Only show this after a particular answer" checked={Boolean(rule)}
                onChecked={(on) => {
                  const first = earlier[0];
                  onChange(on && first ? { field: first.key, value: values(first)[0]?.[0] ?? '' } : null);
                }} />
      {rule && (
        <>
          <Select label="When" value={rule.field}
                  onValue={(key) => onChange({ field: key, value: values(definition.fields.find((f) => f.key === key))[0]?.[0] ?? '' })}
                  options={earlier.map((f) => [f.key, f.label || f.text || f.key])} />
          <Select label={source?.type === 'consent' ? 'Is' : source?.type === 'multiple_choice' ? 'Includes' : 'Is answered'}
                  value={rule.value} onValue={(value) => onChange({ ...rule, value })} options={values(source)} />
          {!source && <small class="field__error">The question this depended on has gone. Choose another.</small>}
        </>
      )}
    </div>
  );
}

/** One option per line. The text is kept as typed (blank lines included) while editing. */
function OptionsEditor({ options, onOptions }: { options: string[]; onOptions: (options: string[]) => void }) {
  const [text, setText] = useState(options.join('\n'));
  return (
    <TextArea label="Options" rows={Math.min(8, Math.max(3, text.split('\n').length + 1))} value={text}
              onValue={(value) => {
                setText(value);
                onOptions(value.split('\n').map((o) => o.trim()).filter(Boolean));
              }}
              hint="One per line." />
  );
}

/** The key answers are stored under: shown, and changeable with care. */
function KeyEditor({ field, definition, onRename }: { field: FormField; definition: FormDefinition; onRename: (key: string) => void }) {
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState(field.key);
  if (isLayout(field.type)) return null;
  if (!editing) {
    return (
      <p class="hint">
        Saved as <code>{field.key}</code>{' '}
        <button type="button" class="link-button" onClick={() => { setValue(field.key); setEditing(true); }}>Change</button>
      </p>
    );
  }
  const valid = /^[a-z][a-z0-9_]{0,39}$/.test(value);
  const taken = definition.fields.some((f) => f.key === value && f.key !== field.key);
  return (
    <div class="inset">
      <Field label="Saved as" value={value} onValue={(v) => setValue(v.toLowerCase())}
             hint="Answers are stored under this name, and exports use it as the column heading. Change it before the form is in use." />
      {!valid && <small class="field__error">Use lower-case letters, digits and _, starting with a letter.</small>}
      {taken && <small class="field__error">Another field already uses it.</small>}
      <div class="actions">
        <Button variant="primary" disabled={!valid || taken} onClick={() => { onRename(value); setEditing(false); }}>Change</Button>
        <Button onClick={() => setEditing(false)}>Cancel</Button>
      </div>
    </div>
  );
}

interface DetailsProps {
  name: string;
  definition: FormDefinition;
  onName: (name: string) => void;
  onChange: (change: Partial<FormDefinition>) => void;
}

export function FormDetails({ name, definition, onName, onChange }: DetailsProps) {
  const [part, setPart] = useState<'words' | 'after'>('words');
  const success = definition.success;
  return (
    <div class="inspector">
      <PartTabs label="Parts of the form" parts={[['words', 'Words'], ['after', 'After sending']]} at={part} onPart={setPart} />
      {part === 'words' ? (
        <div class="form">
          <Field label="Title" value={definition.title} onValue={(title) => onChange({ title })} />
          <TextArea label="Words under the title" value={definition.intro} rows={4} onValue={(intro) => onChange({ intro })}
                    hint="**bold**, *italic*, [link](https://…)" />
          <Field label="Words on the send button" value={definition.submit_label} onValue={(submit_label) => onChange({ submit_label })} />
          <Field label="Your name for it" value={name} onValue={onName} hint="Only you see this." />
        </div>
      ) : (
        <div class="form">
          <Select label="When they've sent it" value={success.kind}
                  onValue={(kind) => onChange({ success: { ...success, kind: kind as typeof success.kind } })}
                  options={[['message', 'Show a thank-you message'], ['redirect', 'Go to another page']]} />
          {success.kind === 'message' ? (
            <TextArea label="Thank-you message" value={success.message} rows={5}
                      onValue={(message) => onChange({ success: { ...success, message } })} />
          ) : (
            <Field label="Web address" type="url" value={success.redirect_url} placeholder="https://yourbusiness.com/thanks"
                   onValue={(redirect_url) => onChange({ success: { ...success, redirect_url } })} />
          )}
          <p class="muted small">To email them a reply too, choose Settings, then Reply to them.</p>
        </div>
      )}
    </div>
  );
}

const SWATCHES = ['#4768da', '#0f766e', '#15803d', '#b45309', '#be123c', '#7c3aed', '#1f2937', '#c2410c'];

/** How the form looks: light or dark, its accent colour, corners and font. */
export function DesignPanel({ theme, onChange }: { theme: Theme; onChange: (theme: Theme) => void }) {
  const [part, setPart] = useState<'colours' | 'shape'>('colours');
  const set = (change: Partial<Theme>) => onChange({ ...theme, ...change });
  return (
    <div class="inspector">
      <PartTabs label="Parts of the look" parts={[['colours', 'Colours'], ['shape', 'Shape and font']]} at={part} onPart={setPart} />
      <div class="form">
        {part === 'colours' && <>
        <div class="segmented" role="group" aria-label="Light or dark">
          <button type="button" class={theme.preset === 'light' ? 'is-active' : ''} onClick={() => set({ preset: 'light' })}>Light</button>
          <button type="button" class={theme.preset === 'dark' ? 'is-active' : ''} onClick={() => set({ preset: 'dark' })}>Dark</button>
        </div>
        <div class="field">
          <span>Accent colour</span>
          <div class="swatches">
            {SWATCHES.map((colour) => (
              <button key={colour} type="button" class={`swatch${theme.accent === colour ? ' is-active' : ''}`} style={{ background: colour }}
                      aria-label={`Use ${colour}`} aria-pressed={theme.accent === colour} onClick={() => set({ accent: colour })} />
            ))}
            <input type="color" value={theme.accent} aria-label="Any colour" onInput={(e) => set({ accent: e.currentTarget.value })} />
          </div>
          <small class="muted">Buttons, links and the outline round the box being filled in.</small>
        </div>
        <ColourField label="Page background" value={theme.page} onValue={(page) => set({ page })} hint="Behind the form on its own page. Embeds are see-through." />
        <ColourField label="Form background" value={theme.card} onValue={(card) => set({ card })} />
        <ColourField label="Text" value={theme.text} onValue={(text) => set({ text })} />
        </>}
        {part === 'shape' && <>
        <label class="field">
          <span>Corners: {theme.radius}px</span>
          <input type="range" min={0} max={24} value={theme.radius} onInput={(e) => set({ radius: Number(e.currentTarget.value) })} />
        </label>
        <Select label="Font" value={theme.font} onValue={(font) => set({ font: font as Theme['font'] })}
                options={[['system', 'Clean (system)'], ['serif', 'Classic (serif)'], ['rounded', 'Friendly (rounded)'], ['mono', 'Typewriter (mono)']]} />
        </>}
        <p class="hint">Visitors see these changes once you publish.</p>
      </div>
    </div>
  );
}

function ColourField({ label, value, onValue, hint }: { label: string; value: string; onValue: (v: string) => void; hint?: string }) {
  return (
    <div class="field">
      <span>{label}</span>
      <div class="colour-field">
        <input type="color" value={value || '#ffffff'} aria-label={label} onInput={(e) => onValue(e.currentTarget.value)} />
        {value ? <button type="button" class="link-button" onClick={() => onValue('')}>Use the {`${label.toLowerCase()}`} from Light/Dark</button>
               : <span class="muted small">From Light/Dark</span>}
      </div>
      {hint && <small class="muted">{hint}</small>}
    </div>
  );
}
