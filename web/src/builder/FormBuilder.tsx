/**
 * The form builder: what to add on the left, the form in the middle, and whatever was clicked
 * on the right. Every change is saved automatically a moment after it's made.
 */

import type { ComponentChildren } from 'preact';
import { useCallback, useEffect, useRef, useState } from 'preact/hooks';
import { api, ApiError, type FieldType, type Form, type FormDefinition } from '../api';
import { AppBar } from '../nav';
import { isBoolean, oneOf, usePref } from '../prefs';
import { Link, onLeave } from '../router';
import { Button, describe, Notice } from '../ui';
import { PartTabs } from '../parts';
import { HowToList, sidesChanged } from '../sides';
import { AddFields, FieldOrder } from './Fields';
import { useHistory } from './history';
import { DesignPanel, FieldInspector, FormDetails } from './Inspector';
import { duplicate, insertAfter, moveTo, newField, remove, update } from './model';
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

export type FormTab = 'build' | 'submissions' | 'figures' | 'settings' | 'share';

/** The bar under the app bar on every screen of one form. */
export function FormBar({ form, active, children }: {
  form: { id: string; name: string; status: string };
  active: FormTab;
  children?: ComponentChildren;
}) {
  const tabs: Array<[FormTab, string, string]> = [
    ['build', 'Build', `/forms/${form.id}`],
    ['submissions', 'Answers', `/forms/${form.id}/submissions`],
    ['figures', 'Figures', `/forms/${form.id}/figures`],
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
  const { definition, change: setDefinition, undo, redo, canUndo, canRedo } = useHistory(initial.definition);
  const [name, setName] = useState(initial.name);
  const [selected, setSelected] = useState<string | null>(initial.definition.fields[0]?.key ?? null);
  const [left, setLeft] = useState<'add' | 'order' | 'how'>('add');
  const [right, setRight] = useState<'question' | 'form' | 'look'>('question');
  const [message, setMessage] = useState<{ words: string; undo?: boolean; share?: boolean; bad?: boolean } | null>(null);
  const [hint, setHint] = usePref('builder-hint', true, isBoolean);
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

  const selectedField = definition.fields.find((f) => f.key === selected) ?? null;

  const [publishing, setPublishing] = useState(false);
  const publish = async () => {
    setPublishing(true);
    try {
      if (pending.current.waiting) await pending.current.save();
      setForm(await api<Form>(`/forms/${initial.id}/publish`, 'POST'));
      setMessage({ words: 'Published. People can see it now.', share: true });
      sidesChanged();
    } catch (e) {
      setMessage({ words: `Couldn't publish: ${describe(e)}`, bad: true });
    } finally {
      setPublishing(false);
    }
  };
  // Saving changes the draft; anything saved after the last publish is unpublished.
  const changed = form.published_version === null || form.unpublished_changes || saveState !== 'saved';

  const select = (key: string) => {
    setSelected(key);
    setRight('question');
  };
  const addField = (type: FieldType) => {
    const field = newField(definition, type);
    setDefinition((d) => insertAfter(d, field, selectedField?.key ?? null));
    select(field.key);
  };
  const copyField = (key: string) => {
    const [next, copyKey] = duplicate(definition, key);
    setDefinition(next);
    select(copyKey);
  };
  const deleteField = (key: string) => {
    const index = definition.fields.findIndex((f) => f.key === key);
    const next = remove(definition, key);
    setDefinition(next);
    setSelected(next.fields[Math.min(index, next.fields.length - 1)]?.key ?? null);
    setMessage({ words: 'Deleted.', undo: true });
  };
  const move = (key: string, index: number) => setDefinition((d) => moveTo(d, key, index));

  useEffect(() => {
    if (!message) return;
    const gone = setTimeout(() => setMessage(null), message.bad ? 12000 : 6000);
    return () => clearTimeout(gone);
  }, [message]);

  // Ctrl or Cmd + Z, except in a box being typed in, which has its own.
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || e.altKey) return;
      if (e.target instanceof HTMLElement && e.target.closest('input, textarea, select')) return;
      const k = e.key.toLowerCase();
      if (k !== 'z' && k !== 'y') return;
      e.preventDefault();
      if (k === 'y' || e.shiftKey) redo(); else undo();
    };
    window.addEventListener('keydown', key);
    return () => window.removeEventListener('keydown', key);
  }, [undo, redo]);

  const at = definition.fields.findIndex((f) => f.key === selected);
  const tools = selectedField && (
    <>
      <button type="button" title="Move up" aria-label="Move up" disabled={at === 0} onClick={() => move(selectedField.key, at - 1)}>↑</button>
      <button type="button" title="Move down" aria-label="Move down" disabled={at === definition.fields.length - 1} onClick={() => move(selectedField.key, at + 1)}>↓</button>
      <button type="button" onClick={() => copyField(selectedField.key)}>Copy</button>
      <button type="button" onClick={() => deleteField(selectedField.key)}>Delete</button>
    </>
  );

  return (
    <div class="editor">
      <AppBar />
      <FormBar form={{ id: initial.id, name: name || 'Untitled form', status: form.status }} active="build">
        <SaveStatus state={saveState} unpublished={form.published_version !== null && changed} />
        <div class="segmented" role="group" aria-label="Undo and redo">
          <button type="button" disabled={!canUndo} onClick={undo} title="Take back the last change">↶ Undo</button>
          <button type="button" disabled={!canRedo} onClick={redo} title="Put it back" aria-label="Redo">↷</button>
        </div>
        <div class="segmented" role="group" aria-label="See it on">
          <button type="button" class={device === 'desktop' ? 'is-active' : ''} aria-pressed={device === 'desktop'} onClick={() => setDevice('desktop')}>Computer</button>
          <button type="button" class={device === 'mobile' ? 'is-active' : ''} aria-pressed={device === 'mobile'} onClick={() => setDevice('mobile')}>Phone</button>
        </div>
        {form.published_version !== null && (
          <a class="btn btn--plain" href={form.url} target="_blank" rel="noopener">View ↗</a>
        )}
        <Button variant="primary" busy={publishing} disabled={!changed || conflict} onClick={() => void publish()}>
          {form.published_version === null ? 'Publish' : changed ? 'Publish changes' : 'Published'}
        </Button>
      </FormBar>

      {saveError && (
        <div class="editor__notice">
          <Notice tone="error">
            Couldn't save: {saveError}
            {conflict && <> <button type="button" class="link-button" onClick={() => location.reload()}>Reload</button></>}
          </Notice>
        </div>
      )}

      <div class="editor__body" ref={body} style={`--left: ${widths.left}px; --right: ${widths.right}px`}>
        <aside class="editor__panel editor__panel--left" aria-label="Questions">
          <PartTabs label="Questions" parts={[['add', '＋ Add'], ['order', '☰ Order'], ['how', '? How to']]} at={left} onPart={setLeft} />
          {left === 'add' && <AddFields onAdd={addField} />}
          {left === 'order' && (
            <FieldOrder definition={definition} selected={selectedField?.key ?? null} onSelect={select}
                        onMove={move} onDuplicate={copyField} onDelete={deleteField} />
          )}
          {left === 'how' && (
            <HowToList
              steps={['Click a question in the form to change its words.', 'Press Add to put in another.', 'Press Publish when you’re happy.']}
              good={['Your work saves itself as you go.', 'Made a mistake? Press Undo.', 'Short forms get more answers.']}
            />
          )}
        </aside>
        <Splitter side="left" width={widths.left} onResize={(w) => resize('left', w)} label="Resize the left panel" />

        <main class="editor__canvas editor__canvas--form" style={{ background: canvasColour(definition.theme) }}>
          {hint && (
            <p class="canvas-hint">
              <strong>Click anything in the form to change it.</strong>
              <button type="button" onClick={() => setHint(false)}>Got it</button>
            </p>
          )}
          <Preview formId={initial.id} definition={definition} device={device} selected={selectedField?.key ?? null}
                   onSelect={select} onForm={() => setRight('form')} tools={tools || undefined} />
        </main>

        <Splitter side="right" width={widths.right} onResize={(w) => resize('right', w)} label="Resize the right panel" />
        <aside class="editor__panel editor__panel--right" aria-label="Change it">
          <PartTabs label="What to change" at={right} onPart={setRight}
                    parts={[['question', '✎ Question'], ['form', '☰ Form'], ['look', '🎨 Look']]} />
          {right === 'question' && (selectedField ? (
            <FieldInspector
              key={selectedField.key}
              field={selectedField}
              definition={definition}
              onChange={(change) => setDefinition((d) => update(d, selectedField.key, change))}
              onRename={(key) => {
                setDefinition((d) => update(d, selectedField.key, { key }));
                setSelected(key);
              }}
            />
          ) : <p class="muted panel-blank">Click a question in the form to change it, or add one from the left.</p>)}
          {right === 'look' && <DesignPanel theme={definition.theme} onChange={(theme) => setDefinition((d) => ({ ...d, theme }))} />}
          {right === 'form' && (
            <FormDetails name={name} definition={definition} onName={setName}
                         onChange={(change) => setDefinition((d) => ({ ...d, ...change }))} />
          )}
        </aside>
      </div>
      {message && (
        <div class={`editor-message-bar${message.bad ? ' is-bad' : ''}`} role="status">
          {message.words}
          {message.undo && <button type="button" onClick={() => { undo(); setMessage(null); }}>Undo</button>}
          {message.share && <Link href={`/forms/${initial.id}/share`}>Share it</Link>}
          <button type="button" aria-label="Close" onClick={() => setMessage(null)}>×</button>
        </div>
      )}
    </div>
  );
}

/** The canvas shows the form's own page colour, so the preview sits on what visitors see. */
function canvasColour(theme: FormDefinition['theme']): string {
  return theme.page || (theme.preset === 'dark' ? '#10151f' : '#f5f7fb');
}

function SaveStatus({ state, unpublished }: { state: SaveState; unpublished: boolean }) {
  const text = { saved: 'Saved', pending: 'Saving…', saving: 'Saving…', error: 'Not saved' }[state];
  return (
    <span class={`save-status save-status--${state}`} role="status"
          title={unpublished ? 'People see the form as it was until you publish these changes.' : undefined}>{text}</span>
  );
}
