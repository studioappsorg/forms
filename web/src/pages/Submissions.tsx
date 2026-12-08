/**
 * The inbox for one form: answers on the left, the selected one on the right.
 * Opening a new answer marks it read. Filters apply to the CSV export too.
 */

import { Modal, ServerPages } from '@studioapps/ui';
import { useEffect, useMemo, useRef, useState } from 'preact/hooks';
import {
  answerText, api, apiUrl, type Form, type InboxView, type Submission, type SubmissionDetail, type SubmissionPage,
  type SubmissionStatus,
} from '../api';
import { ask, FormBox } from '../box';
import { PartTabs } from '../parts';
import { sidesChanged } from '../sides';
import { Button, count, describe, Field, formatDate, Notice, useDebounced, useSubmit } from '../ui';

const VIEWS: Array<[InboxView, string]> = [
  ['inbox', 'All'], ['new', 'New'], ['starred', 'Starred'], ['done', 'Done'], ['spam', 'Spam'],
];
const STATUS_LABELS: Record<SubmissionStatus, string> = { new: 'New', read: 'Read', done: 'Done', spam: 'Spam' };

export function Inbox({ form }: { form: Form }) {
  const [view, setView] = useState<InboxView>('inbox');
  const [search, setSearch] = useState('');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const q = useDebounced(search.trim());
  const query = useMemo(() => {
    const params = new URLSearchParams({ view });
    if (q) params.set('q', q);
    if (from) params.set('from', from);
    if (to) params.set('to', to);
    return params.toString();
  }, [view, q, from, to]);

  const [items, setItems] = useState<Submission[]>([]);
  const [counts, setCounts] = useState<SubmissionPage['counts'] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [box, setBox] = useState<'dates' | 'old' | null>(null);
  const [again, setAgain] = useState(0);
  // A link from a notification email opens that answer: /forms/…/submissions?open=sub_…
  const linked = useRef(new URLSearchParams(location.search).get('open'));
  const [selected, setSelected] = useState<string | null>(linked.current);
  const [checked, setChecked] = useState<Set<string>>(new Set());
  const reload = () => setAgain((n) => n + 1);
  const base = `/forms/${form.id}/submissions`;

  // Only the newest request may fill the screen: a slow old one mustn't replace it.
  const turn = useRef(0);
  const load = async (limit: number, offset: number) => {
    const mine = ++turn.current;
    const page = await api<SubmissionPage>(`${base}?${query}&limit=${limit}&offset=${offset}`);
    if (mine === turn.current) {
      setItems(page.data);
      setCounts(page.counts);
      setChecked(new Set());
      // Keep the selection if it's still listed (or came from a link); else the newest.
      const link = linked.current;
      linked.current = null;
      setSelected((s) => (s && (s === link || page.data.some((i) => i.id === s)) ? s : page.data[0]?.id ?? null));
    }
    return page;
  };

  const patchLocal = (id: string, change: Partial<Submission>) => {
    const before = items.find((s) => s.id === id);
    if (before && counts) {
      // Keep the tab counts right without reloading the list.
      const next = { ...counts };
      if (change.status && change.status !== before.status) {
        next[before.status] -= 1;
        next[change.status] += 1;
        if (before.status === 'spam') next.inbox += 1;
        if (change.status === 'spam') next.inbox -= 1;
      }
      if (change.starred !== undefined && change.starred !== before.starred) next.starred += change.starred ? 1 : -1;
      setCounts(next);
    }
    setItems((list) => list.map((s) => (s.id === id ? { ...s, ...change } : s)));
    if (change.status) sidesChanged();
  };

  const bulk = async (action: string) => {
    if (action === 'delete' && !(await ask(`Delete ${count(checked.size, 'answer')}?`, 'Delete', 'They will be gone for good.'))) return;
    try {
      await api(`${base}/bulk`, 'POST', { ids: [...checked], action });
      reload();
      sidesChanged();
    } catch (e) {
      setError(describe(e));
    }
  };

  const allChecked = items.length > 0 && items.every((i) => checked.has(i.id));
  const filtered = Boolean(q || from || to);

  return (
    <div class="inbox">
      <div class="inbox__top">
        <div class="segmented" role="group" aria-label="Show">
          {VIEWS.filter(([v]) => v !== 'spam' || (counts?.spam ?? 0) > 0 || view === 'spam').map(([v, label]) => (
            <button key={v} type="button" aria-pressed={view === v} class={view === v ? 'is-active' : ''} onClick={() => setView(v)}>
              {label} {counts && <span class="inbox__count">{counts[v as keyof typeof counts] ?? 0}</span>}
            </button>
          ))}
        </div>
        <input class="search" type="search" placeholder="Search answers" aria-label="Search answers"
               value={search} onInput={(e) => setSearch(e.currentTarget.value)} />
        <div class="row-actions">
          <Button onClick={() => setBox('dates')}>{from || to ? `${from ? dayName(from) : 'Start'} to ${to ? dayName(to) : 'now'}` : 'Dates'}</Button>
          <a class="btn btn--plain" href={apiUrl(`/forms/${form.id}/submissions.csv?${query}`)} download>Download</a>
          <Button onClick={() => setBox('old')}>Delete old</Button>
        </div>
      </div>
      {error && <Notice tone="error">{error}</Notice>}
      {message && <Notice tone="success">{message}</Notice>}
      {box === 'dates' && <DatesBox from={from} to={to} onDone={(a, b) => { setFrom(a); setTo(b); setBox(null); }} onClose={() => setBox(null)} />}
      {box === 'old' && (
        <DeleteOldBox base={base} onClose={() => setBox(null)} onDone={(n) => {
          setBox(null);
          setMessage(n ? `Deleted ${count(n, 'answer')}.` : 'No answers were that old.');
          setTimeout(() => setMessage(null), 6000);
          reload();
          sidesChanged();
        }} />
      )}

      <div class="inbox__body">
        <section class="inbox__list" aria-label="Answers">
          <div class="inbox__bulk">
            <label class="check">
              <input type="checkbox" checked={allChecked} disabled={!items.length} aria-label="Select all shown"
                     onChange={(e) => setChecked(e.currentTarget.checked ? new Set(items.map((i) => i.id)) : new Set())} />
            </label>
            {checked.size > 0 ? (
              <div class="row-actions">
                <Button onClick={() => void bulk('done')}>Done</Button>
                <Button onClick={() => void bulk('new')}>{view === 'spam' ? 'Not spam' : 'New'}</Button>
                {view !== 'spam' && <Button onClick={() => void bulk('spam')}>Spam</Button>}
                <Button variant="danger" onClick={() => void bulk('delete')}>Delete</Button>
              </div>
            ) : <span class="muted small">Tick some to change them together</span>}
          </div>
          <ServerPages<Submission>
            of={query} again={again} row={62} head={0} problem={describe} load={load}
            empty={(
              <p class="muted inbox__empty">
                {filtered ? 'Nothing matches.'
                  : form.published_version === null ? 'Publish the form to start receiving answers.'
                  : 'No answers here yet.'}
              </p>
            )}
          >
            {() => (
              <ol class="inbox__items">
                {items.map((item) => (
                  <li key={item.id} class={`inbox-item${item.id === selected ? ' is-selected' : ''}${item.status === 'new' ? ' is-new' : ''}`}>
                    <input type="checkbox" aria-label="Select" checked={checked.has(item.id)}
                           onChange={(e) => {
                             const next = new Set(checked);
                             if (e.currentTarget.checked) next.add(item.id); else next.delete(item.id);
                             setChecked(next);
                           }} />
                    <button type="button" class="inbox-item__main" onClick={() => setSelected(item.id)}>
                      <span class="inbox-item__who">{item.name || item.email || 'No name'}</span>
                      <span class="inbox-item__when">{shortDate(item.created_at)}</span>
                      <span class="inbox-item__preview">{preview(item) || ' '}</span>
                    </button>
                    <button type="button" class={`star${item.starred ? ' is-on' : ''}`} aria-pressed={item.starred}
                            aria-label={item.starred ? 'Unstar' : 'Star'}
                            onClick={() => {
                              patchLocal(item.id, { starred: !item.starred });
                              void api(`${base}/${item.id}`, 'PATCH', { starred: !item.starred }).catch((e: unknown) => setError(describe(e)));
                            }}>★</button>
                  </li>
                ))}
              </ol>
            )}
          </ServerPages>
        </section>

        <section class="inbox__detail" aria-label="The selected answer">
          {selected
            ? <Detail key={selected} base={base} id={selected}
                      onChange={(s) => patchLocal(s.id, s)}
                      onDeleted={() => { setSelected(null); reload(); sidesChanged(); }} />
            : <p class="muted inbox__empty">Choose an answer to read it.</p>}
        </section>
      </div>
    </div>
  );
}

function DatesBox({ from, to, onDone, onClose }: { from: string; to: string; onDone: (from: string, to: string) => void; onClose: () => void }) {
  const [a, setA] = useState(from);
  const [b, setB] = useState(to);
  return (
    <FormBox title="Show answers from" action="Show them" onClose={onClose}
             extra={(from || to) && <Button onClick={() => onDone('', '')}>Any date</Button>}
             onSubmit={(e) => { e.preventDefault(); onDone(a, b); }}>
      <div class="form-grid">
        <label class="field"><span>First day</span><input type="date" value={a} onInput={(e) => setA(e.currentTarget.value)} /></label>
        <label class="field"><span>Last day</span><input type="date" value={b} onInput={(e) => setB(e.currentTarget.value)} /></label>
      </div>
      <p class="hint">Download gives you these too.</p>
    </FormBox>
  );
}

function DeleteOldBox({ base, onDone, onClose }: { base: string; onDone: (deleted: number) => void; onClose: () => void }) {
  const [days, setDays] = useState('365');
  const n = Number(days);
  const { busy, error, onSubmit } = useSubmit(async () => {
    onDone((await api<{ deleted: number }>(`${base}/delete-older`, 'POST', { days: n })).deleted);
  });
  return (
    <Modal title="Delete old answers" intro="They will be gone for good." onClose={onClose}>
      <form class="ui-modal__form" onSubmit={onSubmit}>
        <div class="ui-modal__body">
          {error && <Notice tone="error">{error}</Notice>}
          <Field label="Delete answers older than this many days" type="number" value={days} onValue={setDays} hint="365 is a year." />
        </div>
        <div class="ui-modal__foot">
          <Button type="submit" variant="danger" busy={busy} disabled={!Number.isInteger(n) || n < 1 || n > 36500}>Delete them</Button>
          <Button onClick={onClose}>Cancel</Button>
        </div>
      </form>
    </Modal>
  );
}

function Detail({ base, id, onChange, onDeleted }: {
  base: string; id: string; onChange: (s: Submission) => void; onDeleted: () => void;
}) {
  const [detail, setDetail] = useState<SubmissionDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState('');
  const [part, setPart] = useState<'answer' | 'notes' | 'more'>('answer');

  useEffect(() => {
    api<SubmissionDetail>(`${base}/${id}`)
      .then(async (d) => {
        if (d.status === 'new') {
          d = await api<SubmissionDetail>(`${base}/${id}`, 'PATCH', { status: 'read' });
          onChange(d);
        }
        setDetail(d);
      })
      .catch((e: unknown) => setError(describe(e)));
  }, [id]);

  const update = async (change: { status?: SubmissionStatus; starred?: boolean }) => {
    try {
      const d = await api<SubmissionDetail>(`${base}/${id}`, 'PATCH', change);
      setDetail(d);
      onChange(d);
    } catch (e) {
      setError(describe(e));
    }
  };
  const addNote = async (event: Event) => {
    event.preventDefault();
    if (!note.trim()) return;
    try {
      await api(`${base}/${id}/notes`, 'POST', { body: note });
      setNote('');
      setDetail(await api<SubmissionDetail>(`${base}/${id}`));
    } catch (e) {
      setError(describe(e));
    }
  };
  const retry = async (jobId: string) => {
    try {
      await api(`${base}/${id}/jobs/${jobId}/retry`, 'POST');
      setDetail(await api<SubmissionDetail>(`${base}/${id}`));
    } catch (e) {
      setError(describe(e));
    }
  };
  const remove = async () => {
    if (!(await ask('Delete this answer?', 'Delete', 'It will be gone for good.'))) return;
    try {
      await api(`${base}/${id}`, 'DELETE');
      onDeleted();
    } catch (e) {
      setError(describe(e));
    }
  };

  if (error) return <Notice tone="error">{error}</Notice>;
  if (!detail) return <p class="muted inbox__empty">Loading…</p>;
  const extra = Object.keys(detail.answers).filter((k) => !detail.fields.some((f) => f.key === k));

  return (
    <article class="answer">
      <header class="answer__head">
        <div>
          <h2>{detail.name || detail.email || 'No name'}</h2>
          <p class="muted small">
            {detail.email && <><a href={`mailto:${detail.email}`}>{detail.email}</a> · </>}
            Sent {formatDate(detail.created_at)}
          </p>
        </div>
        <div class="row-actions">
          <select class="inline-select" value={detail.status} aria-label="Status"
                  onChange={(e) => void update({ status: e.currentTarget.value as SubmissionStatus })}>
            {(Object.keys(STATUS_LABELS) as SubmissionStatus[]).map((s) => <option key={s} value={s}>{STATUS_LABELS[s]}</option>)}
          </select>
          <Button onClick={() => void update({ starred: !detail.starred })}>{detail.starred ? '★ Starred' : '☆ Star'}</Button>
          <Button variant="danger" onClick={() => void remove()}>Delete</Button>
        </div>
      </header>

      {detail.status === 'spam' && (
        <Notice tone="error">
          In the Spam folder{detail.spam_reason ? `: ${detail.spam_reason}` : ''}. No emails were sent for it.
          {' '}<button type="button" class="link-button" onClick={() => void update({ status: 'new' })}>Not spam</button>
        </Notice>
      )}

      <PartTabs label="About this answer" at={part} onPart={setPart}
                parts={[['answer', 'Answer'], ['notes', detail.notes.length ? `Notes (${detail.notes.length})` : 'Notes'],
                  ['more', detail.jobs.some((j) => j.status === 'failed') ? <>Details <span class="dot" title="Something didn't send" /></> : 'Details']]} />

      {part === 'answer' && <dl class="answers">
        {detail.fields.map((f) => (
          <div key={f.key}>
            <dt>{f.label}</dt>
            <dd>
              {f.type === 'file' ? (
                detail.files.filter((file) => file.field_key === f.key).map((file) => (
                  <div key={file.id}>
                    <a href={apiUrl(`${base}/${detail.id}/files/${file.id}`)} download>⇩ {file.name}</a>
                    <span class="muted small"> {Math.max(1, Math.round(file.size / 1024)).toLocaleString()} KB</span>
                  </div>
                ))
              ) : null}
              {f.type !== 'file' && (answerText(detail.answers[f.key]) || <span class="muted">—</span>)}
              {f.type === 'file' && !detail.files.some((file) => file.field_key === f.key) && (
                <span class="muted">{answerText(detail.answers[f.key]) || '—'}</span>
              )}
            </dd>
          </div>
        ))}
        {extra.map((key) => (
          <div key={key}>
            <dt>{key}</dt>
            <dd>{answerText(detail.answers[key])}</dd>
          </div>
        ))}
      </dl>}

      {part === 'notes' && <section class="notes">
        {detail.notes.map((n) => (
          <div key={n.id} class="note">
            <p>{n.body}</p>
            <small class="muted">{n.author} · {formatDate(n.created_at)}</small>
          </div>
        ))}
        <form class="note-form" onSubmit={(e) => void addNote(e)}>
          <textarea rows={2} placeholder="Add a note, e.g. called back, quote sent" aria-label="New note"
                    value={note} onInput={(e) => setNote(e.currentTarget.value)} />
          <Button type="submit" disabled={!note.trim()}>Add note</Button>
        </form>
      </section>}

      {part === 'more' && detail.consents.length > 0 && (
        <section class="notes">
          <h3>Consent given</h3>
          {detail.consents.map((c) => (
            <div key={c.field_key} class="note">
              <p>“{c.wording}”</p>
              <small class="muted">Ticked {formatDate(c.created_at)}, on version {detail.version} of the form</small>
            </div>
          ))}
        </section>
      )}

      {part === 'more' && detail.jobs.length > 0 && (
        <section class="notes">
          <h3>Emails and passing on</h3>
          <ul class="jobs">
            {detail.jobs.map((job) => (
              <li key={job.id}>
                <span class={`badge badge--${job.status === 'done' ? 'good' : job.status === 'failed' ? 'bad' : 'accent'}`}>
                  {job.status === 'done' ? 'Sent' : job.status === 'failed' ? 'Failed' : job.attempts ? 'Retrying' : 'Waiting'}
                </span>
                <span>{jobLabel(job.kind, job.template)} {job.to}</span>
                {job.last_error && job.status !== 'done' && <span class="muted small">{job.last_error}</span>}
                {job.status === 'failed' && (
                  <button type="button" class="link-button" onClick={() => void retry(job.id)}>Try again</button>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      {part === 'more' && <section class="notes">
        <h3>For the record</h3>
        <dl class="facts">
          <div><dt>Form version</dt><dd>{detail.version}</dd></div>
          {detail.referrer && <div><dt>Sent from</dt><dd>{detail.referrer}</dd></div>}
          {detail.ip && <div><dt>IP address</dt><dd>{detail.ip}</dd></div>}
          <div><dt>ID</dt><dd><code>{detail.id}</code></dd></div>
        </dl>
      </section>}
    </article>
  );
}

function jobLabel(kind: string, template: string | null): string {
  if (kind === 'email') return template === 'autoreply' ? 'Reply to' : 'Notification to';
  if (kind === 'campaign') return 'Campaign list:';
  if (kind === 'ledger') return 'Ledger task';
  if (kind === 'webhook') return 'Webhook';
  return kind;
}

function preview(item: Submission): string {
  const skip = new Set([item.name, item.email]);
  const parts = Object.values(item.answers).map(answerText).filter((t) => t && !skip.has(t) && t !== 'Yes' && t !== 'No');
  return parts.join(' · ').slice(0, 160);
}

const today = () => new Date().toDateString();
const timeFormat = new Intl.DateTimeFormat(undefined, { timeStyle: 'short' });
const dayFormat = new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short' });
const dayName = (day: string) => dayFormat.format(new Date(`${day}T12:00:00`));
function shortDate(iso: string): string {
  const d = new Date(iso);
  return d.toDateString() === today() ? timeFormat.format(d) : dayFormat.format(d);
}
