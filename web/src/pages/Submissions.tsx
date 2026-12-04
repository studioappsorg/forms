/**
 * The inbox for one form: answers on the left, the selected one on the right.
 * Opening a new answer marks it read. Filters apply to the CSV export too.
 */

import { useEffect, useMemo, useRef, useState } from 'preact/hooks';
import {
  answerText, api, type Form, type InboxView, type Submission, type SubmissionDetail, type SubmissionPage,
  type SubmissionStatus,
} from '../api';
import { Button, describe, formatDate, Notice, useDebounced } from '../ui';
import { FormPage } from './FormPage';
import { StatsStrip } from './Stats';

const VIEWS: Array<[InboxView, string]> = [
  ['inbox', 'All'], ['new', 'New'], ['starred', 'Starred'], ['done', 'Done'], ['spam', 'Spam'],
];
const STATUS_LABELS: Record<SubmissionStatus, string> = { new: 'New', read: 'Read', done: 'Done', spam: 'Spam' };

export function Submissions({ formId }: { formId: string }) {
  return (
    <FormPage formId={formId} tab="submissions" wide>
      {(form) => (
        <>
          {form.published_version !== null && <StatsStrip formId={form.id} />}
          <Inbox form={form} />
        </>
      )}
    </FormPage>
  );
}

function Inbox({ form }: { form: Form }) {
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
  const [cursor, setCursor] = useState<string | null>(null);
  const [state, setState] = useState<'loading' | 'ready' | 'error'>('loading');
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  // A link from a notification email opens that answer: /forms/…/submissions?open=sub_…
  const linked = useRef(new URLSearchParams(location.search).get('open'));
  const [selected, setSelected] = useState<string | null>(linked.current);
  const [checked, setChecked] = useState<Set<string>>(new Set());
  const reload = () => setVersion((v) => v + 1);
  const base = `/forms/${form.id}/submissions`;

  useEffect(() => {
    let current = true;
    setState('loading');
    api<SubmissionPage>(`${base}?${query}&limit=50`)
      .then((page) => {
        if (!current) return;
        setItems(page.data);
        setCounts(page.counts);
        setCursor(page.next_cursor);
        setState('ready');
        setChecked(new Set());
        // Keep the selection if it's still listed (or came from a link); else the newest.
        setSelected((s) => (s && (s === linked.current || page.data.some((i) => i.id === s)) ? s : page.data[0]?.id ?? null));
        linked.current = null;
      })
      .catch((e: unknown) => {
        if (!current) return;
        setError(describe(e));
        setState('error');
      });
    return () => {
      current = false;
    };
  }, [query, version]);

  const more = () => {
    if (!cursor) return;
    api<SubmissionPage>(`${base}?${query}&limit=50&cursor=${encodeURIComponent(cursor)}`)
      .then((page) => {
        setItems((prev) => [...prev, ...page.data]);
        setCursor(page.next_cursor);
      })
      .catch((e: unknown) => setError(describe(e)));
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
  };

  const bulk = async (action: string) => {
    if (action === 'delete' && !confirm(`Delete ${checked.size} answer${checked.size === 1 ? '' : 's'}? This can't be undone.`)) return;
    try {
      await api(`${base}/bulk`, 'POST', { ids: [...checked], action });
      reload();
    } catch (e) {
      setError(describe(e));
    }
  };

  const deleteOlder = async () => {
    const answer = prompt('Delete every answer older than how many days?', '365');
    const days = Number(answer);
    if (!answer || !Number.isInteger(days) || days < 1) return;
    try {
      const result = await api<{ deleted: number }>(`${base}/delete-older`, 'POST', { days });
      alert(`Deleted ${result.deleted} answer${result.deleted === 1 ? '' : 's'}.`);
      reload();
    } catch (e) {
      setError(describe(e));
    }
  };

  const allChecked = items.length > 0 && items.every((i) => checked.has(i.id));
  const filtered = Boolean(q || from || to);

  return (
    <div class="inbox">
      <div class="inbox__top">
        <div class="tabs inbox__views" role="tablist">
          {VIEWS.filter(([v]) => v !== 'spam' || (counts?.spam ?? 0) > 0 || view === 'spam').map(([v, label]) => (
            <button key={v} type="button" role="tab" aria-selected={view === v} class={view === v ? 'is-active' : ''}
                    onClick={() => setView(v)}>
              {label}{counts && <span class="tabs__count">{counts[v as keyof typeof counts] ?? 0}</span>}
            </button>
          ))}
        </div>
        <div class="toolbar inbox__filters">
          <input class="search" type="search" placeholder="Search answers" aria-label="Search answers"
                 value={search} onInput={(e) => setSearch(e.currentTarget.value)} />
          <label class="inline-field">From <input type="date" value={from} onInput={(e) => setFrom(e.currentTarget.value)} /></label>
          <label class="inline-field">To <input type="date" value={to} onInput={(e) => setTo(e.currentTarget.value)} /></label>
          <a class="btn btn--plain" href={`/api/v1/forms/${form.id}/submissions.csv?${query}`} download>Export CSV</a>
          <Button onClick={() => void deleteOlder()}>Delete old…</Button>
        </div>
      </div>
      {error && <Notice tone="error">{error}</Notice>}

      <div class="inbox__body">
        <section class="inbox__list" aria-label="Answers">
          <div class="inbox__bulk">
            <label class="check">
              <input type="checkbox" checked={allChecked} aria-label="Select all shown"
                     onChange={(e) => setChecked(e.currentTarget.checked ? new Set(items.map((i) => i.id)) : new Set())} />
            </label>
            {checked.size > 0 ? (
              <div class="row-actions">
                <span class="muted small">{checked.size} selected</span>
                <Button onClick={() => void bulk('read')}>Mark read</Button>
                <Button onClick={() => void bulk('done')}>Done</Button>
                {view === 'spam'
                  ? <Button onClick={() => void bulk('new')}>Not spam</Button>
                  : <Button onClick={() => void bulk('new')}>Mark new</Button>}
                <Button variant="danger" onClick={() => void bulk('delete')}>Delete</Button>
              </div>
            ) : (
              <span class="muted small">{state === 'ready' ? `${items.length}${cursor ? '+' : ''} shown` : ''}</span>
            )}
          </div>
          {state === 'loading' && <p class="muted inbox__empty">Loading…</p>}
          {state === 'ready' && !items.length && (
            <div class="inbox__empty">
              {filtered ? <p class="muted">Nothing matches these filters.</p>
                : form.published_version === null ? <p class="muted">Publish the form to start receiving answers.</p>
                : <p class="muted">No answers here yet.</p>}
            </div>
          )}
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
                  <span class="inbox-item__who">{item.name || item.email || 'Anonymous'}</span>
                  <span class="inbox-item__when">{shortDate(item.created_at)}</span>
                  <span class="inbox-item__preview">{preview(item)}</span>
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
          {cursor && <div class="more"><Button onClick={more}>Show more</Button></div>}
        </section>

        <section class="inbox__detail" aria-label="The selected answer">
          {selected
            ? <Detail key={selected} base={base} id={selected}
                      onChange={(s) => patchLocal(s.id, s)}
                      onDeleted={() => { setSelected(null); reload(); }} />
            : <p class="muted inbox__empty">Choose an answer to read it.</p>}
        </section>
      </div>
    </div>
  );
}

function Detail({ base, id, onChange, onDeleted }: {
  base: string; id: string; onChange: (s: Submission) => void; onDeleted: () => void;
}) {
  const [detail, setDetail] = useState<SubmissionDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState('');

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
    if (!confirm("Delete this answer? This can't be undone.")) return;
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
          <h2>{detail.name || detail.email || 'Anonymous'}</h2>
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

      <dl class="answers">
        {detail.fields.map((f) => (
          <div key={f.key}>
            <dt>{f.label}</dt>
            <dd>
              {f.type === 'file' ? (
                detail.files.filter((file) => file.field_key === f.key).map((file) => (
                  <div key={file.id}>
                    <a href={`/api/v1${base}/${detail.id}/files/${file.id}`} download>⇩ {file.name}</a>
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
      </dl>

      <section class="notes">
        <h3>Notes</h3>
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
      </section>

      {detail.consents.length > 0 && (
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

      {detail.jobs.length > 0 && (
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

      <details class="answer__meta">
        <summary>Details</summary>
        <dl class="facts">
          <div><dt>Form version</dt><dd>{detail.version}</dd></div>
          {detail.referrer && <div><dt>Sent from</dt><dd>{detail.referrer}</dd></div>}
          {detail.ip && <div><dt>IP address</dt><dd>{detail.ip}</dd></div>}
          <div><dt>ID</dt><dd><code>{detail.id}</code></dd></div>
        </dl>
      </details>
    </article>
  );
}

function jobLabel(kind: string, template: string | null): string {
  if (kind === 'email') return template === 'autoreply' ? 'Reply to' : 'Notification to';
  if (kind === 'mailstudio') return 'MailStudio list:';
  if (kind === 'ledgerstudio') return 'LedgerStudio task';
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
function shortDate(iso: string): string {
  const d = new Date(iso);
  return d.toDateString() === today() ? timeFormat.format(d) : dayFormat.format(d);
}
