/** All forms, newest first, and starting a new one. */

import { useState } from 'preact/hooks';
import { api, type Form, type FormStatus, type FormSummary, type FormTemplate } from '../api';
import { Link, navigate } from '../router';
import {
  Button, EmptyState, Field, formatDate, Notice, PageHeader, useDebounced, useLoad, usePaged, useSubmit,
} from '../ui';

export const STATUS_LABELS: Record<FormStatus, string> = { draft: 'Draft', open: 'Open', closed: 'Closed' };

export function Forms() {
  const [creating, setCreating] = useState(false);
  const [search, setSearch] = useState('');
  const q = useDebounced(search.trim());
  const forms = usePaged<FormSummary>(q ? `/forms?q=${encodeURIComponent(q)}` : '/forms');

  return (
    <>
      <PageHeader
        title="Forms"
        intro="Contact, enquiry and quote-request forms for your website."
        actions={!creating && <Button variant="primary" onClick={() => setCreating(true)}>New form</Button>}
      />
      {creating && <NewForm onCancel={() => setCreating(false)} />}
      {(forms.items.length > 0 || q) && (
        <div class="toolbar">
          <input class="search" type="search" placeholder="Search forms" aria-label="Search forms"
                 value={search} onInput={(e) => setSearch(e.currentTarget.value)} />
        </div>
      )}
      {forms.error && <Notice tone="error">{forms.error}</Notice>}
      {forms.state === 'loading' && <p class="muted">Loading…</p>}
      {forms.state === 'ready' && !forms.items.length && !creating && (
        q ? <EmptyState title="No forms match" /> : (
          <EmptyState title="No forms yet">
            <p>Start with a ready-made contact form and change it to suit.</p>
            <p style={{ marginTop: '14px' }}><Button variant="primary" onClick={() => setCreating(true)}>New form</Button></p>
          </EmptyState>
        )
      )}
      {forms.items.length > 0 && (
        <table class="table">
          <thead>
            <tr><th>Form</th><th>Status</th><th>Answers</th><th>Changed</th></tr>
          </thead>
          <tbody>
            {forms.items.map((form) => (
              <tr key={form.id}>
                <td>
                  <Link href={`/forms/${form.id}`} class="row-link"><strong>{form.name}</strong></Link>
                  <div class="muted small">/f/{form.slug}</div>
                </td>
                <td>
                  <span class={`badge badge--${form.status}`}>{STATUS_LABELS[form.status]}</span>
                  {form.unpublished_changes && form.published_version !== null && <div class="muted small">Unpublished changes</div>}
                </td>
                <td>
                  <Link href={`/forms/${form.id}/submissions`} class="row-link">{form.submissions ?? 0}</Link>
                  {form.new_submissions ? <span class="badge badge--accent">{form.new_submissions} new</span> : null}
                </td>
                <td>{formatDate(form.updated_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {forms.hasMore && (
        <div class="more"><Button busy={forms.loadingMore} onClick={forms.more}>Show more</Button></div>
      )}
    </>
  );
}

function NewForm({ onCancel }: { onCancel: () => void }) {
  const [name, setName] = useState('');
  const [starter, setStarter] = useState('contact');
  const [templates] = useLoad(() => api<{ data: FormTemplate[] }>('/templates'));
  const { busy, error, onSubmit } = useSubmit(async () => {
    const form = await api<Form>('/forms', 'POST', { name, starter });
    navigate(`/forms/${form.id}`);
  });
  return (
    <form class="card form-card" onSubmit={onSubmit}>
      <h2>New form</h2>
      {error && <Notice tone="error">{error}</Notice>}
      <Field label="Name" value={name} onValue={setName} placeholder="e.g. Website enquiry" required
             hint="For you. You'll choose the title visitors see next." />
      <fieldset class="consent">
        <legend>Start with</legend>
        <div class="presets presets--grid">
          {templates.state === 'ready' && templates.data.data.map((t) => (
            <button key={t.id} type="button" class={`preset${starter === t.id ? ' is-active' : ''}`} onClick={() => setStarter(t.id)}
                    aria-pressed={starter === t.id}>
              <strong>{t.name}</strong>
              <small>{t.description}</small>
            </button>
          ))}
        </div>
      </fieldset>
      <div class="actions">
        <Button type="submit" variant="primary" busy={busy}>Create and edit</Button>
        <Button onClick={onCancel}>Cancel</Button>
      </div>
    </form>
  );
}
