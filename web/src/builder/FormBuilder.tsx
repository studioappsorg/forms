/**
 * The form builder: fields on the left, the live preview in the middle, settings on the
 * right. Every change is saved automatically a moment after it's made.
 */

import type { ComponentChildren } from 'preact';
import { useCallback, useEffect, useRef, useState } from 'preact/hooks';
import { api, ApiError, type FieldType, type Form, type FormDefinition } from '../api';
import { AppBar } from '../nav';
import { oneOf, usePref } from '../prefs';
import { Link, onLeave } from '../router';
import { Button, describe, Notice } from '../ui';
import { DesignPanel, FieldInspector, FormDetails } from './Inspector';
import { duplicate, insertAfter, moveTo, newField, remove, update } from './model';
import { Outline, type Selection } from './Outline';
import { Preview } from './Preview';
import { Splitter, usePanelWidths } from './Splitter';

const SAVE_DELAY_MS = 800;
type SaveState = 'saved' | 'pending' | 'saving' | 'error';

export function FormBuilder({ formId }: { formId: string }) {
  const [form, setForm] = useState<Form | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    api<Form>(`/forms/${formId}`).then(setForm).catch((e: unknown) => setLoadError(describe(e)));
  }, [formId]);

  if (loadError) {
    return (
      <div class="editor">
        <AppBar />
        <div class="editor-message">
          <Notice tone="error">{loadError}</Notice>
          <Link href="/forms">← Back to forms</Link>
        </div>
      </div>
    );
  }
  if (!form) {
    return (
      <div class="editor">
        <AppBar />
        <p class="editor-message muted">Opening the form…</p>
      </div>
    );
  }
  return <Builder initial={form} />;
}

export type FormTab = 'build' | 'submissions' | 'settings' | 'share';

/** The bar under the app bar on every screen of one form. */
export function FormBar({ form, active, children }: {
  form: { id: string; name: string; status: string };
  active: FormTab;
  children?: ComponentChildren;
}) {
  const tabs: Array<[FormTab, string, string]> = [
    ['build', 'Build', `/forms/${form.id}`],
    ['submissions', 'Answers', `/forms/${form.id}/submissions`],
    ['settings', 'Settings', `/forms/${form.id}/settings`],
    ['share', 'Share', `/forms/${form.id}/share`],
  ];
  return (
    <header class="editor__bar">
      <Link href="/forms" class="editor__back">← Forms</Link>
      <div class="editor__title">
        <strong>{form.name}</strong>
        <span class={`badge badge--${form.status}`}>{form.status === 'draft' ? 'Draft' : form.status === 'open' ? 'Open' : 'Closed'}</span>
      </div>
      <nav class="form-tabs" aria-label="This form">
        {tabs.map(([key, label, href]) => (
          <Link key={key} href={href} class={`form-tabs__link${key === active ? ' is-active' : ''}`}
                aria-current={key === active ? 'page' : undefined}>{label}</Link>
        ))}
      </nav>
      <div class="editor__controls">{children}</div>
    </header>
  );
}

function Builder({ initial }: { initial: Form }) {
  const [form, setForm] = useState<Form>(initial);
  const [definition, setDefinition] = useState<FormDefinition>(initial.definition);
  const [name, setName] = useState(initial.name);
  const [selection, setSelection] = useState<Selection>(initial.definition.fields[0]?.key ?? 'form');
  const [device, setDevice] = usePref('builder-device', 'desktop', oneOf('desktop', 'mobile'));
  const [saveState, setSaveState] = useState<SaveState>('saved');
  const [saveError, setSaveError] = useState<string | null>(null);
  const [conflict, setConflict] = useState(false);
  const revision = useRef(initial.revision);
  const firstRender = useRef(true);

  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const save = useCallback(async () => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    setSaveState('saving');
    try {
      const saved = await api<Form>(`/forms/${initial.id}`, 'PATCH', {
        name: name.trim() || 'Untitled form', definition, revision: revision.current,
      });
      revision.current = saved.revision;
      setForm(saved);
      setSaveState('saved');
      setSaveError(null);
    } catch (e) {
      setSaveState('error');
      setSaveError(describe(e));
      if (e instanceof ApiError && e.status === 409) setConflict(true);
      throw e;
    }
  }, [definition, name, initial.id]);

  useEffect(() => {
    if (firstRender.current) {
      firstRender.current = false;
      return;
    }
    if (conflict) return;
    setSaveState('pending');
    timer.current = setTimeout(() => void save().catch(() => undefined), SAVE_DELAY_MS);
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, [save, conflict]);

  // Leaving the builder within the app saves anything still waiting first.
  const pending = useRef({ save, waiting: false });
  pending.current = { save, waiting: !conflict && (saveState === 'pending' || saveState === 'saving') };
  useEffect(() => {
    const flush = () => (pending.current.waiting ? pending.current.save() : undefined);
    const removeGuard = onLeave(flush);
    return () => {
      removeGuard();
      if (pending.current.waiting) void pending.current.save().catch(() => undefined);
    };
  }, []);

  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => {
      if (saveState === 'pending' || saveState === 'saving') event.preventDefault();
    };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [saveState]);

  const body = useRef<HTMLDivElement>(null);
  const { widths, resize } = usePanelWidths(body);

  const selectedField = selection !== 'form' && selection !== 'design' ? definition.fields.find((f) => f.key === selection) ?? null : null;

  const [publishing, setPublishing] = useState(false);
  const [publishError, setPublishError] = useState<string | null>(null);
  const publish = async () => {
    setPublishing(true);
    setPublishError(null);
    try {
      if (pending.current.waiting) await pending.current.save();
      setForm(await api<Form>(`/forms/${initial.id}/publish`, 'POST'));
    } catch (e) {
      setPublishError(describe(e));
    } finally {
      setPublishing(false);
    }
  };
  // Saving changes the draft; anything saved after the last publish is unpublished.
  const changed = form.published_version === null || form.unpublished_changes || saveState !== 'saved';

  const addField = (type: FieldType) => {
    const field = newField(definition, type);
    setDefinition((d) => insertAfter(d, field, selectedField?.key ?? null));
    setSelection(field.key);
  };

  return (
    <div class="editor">
      <AppBar />
      <FormBar form={{ id: initial.id, name: name || 'Untitled form', status: form.status }} active="build">
        <SaveStatus state={saveState} />
        <div class="segmented" role="group" aria-label="Preview width">
          <button type="button" class={device === 'desktop' ? 'is-active' : ''} onClick={() => setDevice('desktop')}>Desktop</button>
          <button type="button" class={device === 'mobile' ? 'is-active' : ''} onClick={() => setDevice('mobile')}>Mobile</button>
        </div>
        {form.published_version !== null && (
          <a class="btn btn--plain" href={form.url} target="_blank" rel="noopener">View ↗</a>
        )}
        <Button variant="primary" busy={publishing} disabled={!changed || conflict} onClick={() => void publish()}>
          {form.published_version === null ? 'Publish' : changed ? 'Publish changes' : 'Published'}
        </Button>
      </FormBar>

      {publishError && (
        <div class="editor__notice"><Notice tone="error">Couldn't publish: {publishError}</Notice></div>
      )}
      {form.published_version !== null && changed && !publishError && (
        <div class="editor__notice editor__notice--quiet">
          <span class="muted small">Visitors see the last published version until you publish these changes.</span>
        </div>
      )}

      {saveError && (
        <div class="editor__notice">
          <Notice tone="error">
            Couldn't save: {saveError}
            {conflict && <> <button type="button" class="link-button" onClick={() => location.reload()}>Reload</button></>}
          </Notice>
        </div>
      )}

      <div class="editor__body" ref={body} style={`--left: ${widths.left}px; --right: ${widths.right}px`}>
        <aside class="editor__panel editor__panel--left">
          <Outline
            definition={definition}
            selection={selection}
            onSelect={setSelection}
            onAdd={addField}
            onMove={(key, index) => setDefinition((d) => moveTo(d, key, index))}
          />
        </aside>
        <Splitter side="left" width={widths.left} onResize={(w) => resize('left', w)} label="Resize the fields panel" />

        <main class="editor__canvas editor__canvas--form" style={{ background: canvasColour(definition.theme) }}>
          <Preview formId={initial.id} definition={definition} device={device}
                   selected={selectedField?.key ?? null} onSelect={setSelection} />
        </main>

        <Splitter side="right" width={widths.right} onResize={(w) => resize('right', w)} label="Resize the settings panel" />
        <aside class="editor__panel editor__panel--right">
          {selectedField ? (
            <FieldInspector
              key={selectedField.key}
              field={selectedField}
              definition={definition}
              onChange={(change) => setDefinition((d) => update(d, selectedField.key, change))}
              onRename={(key) => {
                setDefinition((d) => update(d, selectedField.key, { key }));
                setSelection(key);
              }}
              onMove={(delta) => setDefinition((d) => moveTo(d, selectedField.key, d.fields.findIndex((f) => f.key === selectedField.key) + delta))}
              onDuplicate={() => {
                const [next, copyKey] = duplicate(definition, selectedField.key);
                setDefinition(next);
                setSelection(copyKey);
              }}
              onDelete={() => {
                const index = definition.fields.findIndex((f) => f.key === selectedField.key);
                const next = remove(definition, selectedField.key);
                setDefinition(next);
                setSelection(next.fields[Math.min(index, next.fields.length - 1)]?.key ?? 'form');
              }}
            />
          ) : selection === 'design' ? (
            <DesignPanel theme={definition.theme} onChange={(theme) => setDefinition((d) => ({ ...d, theme }))} />
          ) : (
            <FormDetails name={name} definition={definition} onName={setName}
                         onChange={(change) => setDefinition((d) => ({ ...d, ...change }))} />
          )}
        </aside>
      </div>
    </div>
  );
}

/** The canvas shows the form's own page colour, so the preview sits on what visitors see. */
function canvasColour(theme: FormDefinition['theme']): string {
  return theme.page || (theme.preset === 'dark' ? '#10151f' : '#f5f7fb');
}

function SaveStatus({ state }: { state: SaveState }) {
  const text = { saved: 'All changes saved', pending: 'Unsaved changes', saving: 'Saving…', error: 'Not saved' }[state];
  return <span class={`save-status save-status--${state}`} role="status">{text}</span>;
}
