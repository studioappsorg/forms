/** All forms, newest first, and starting a new one. */

import { ServerPages } from '@studioapps/ui';
import { useState } from 'preact/hooks';
import { api, type Form, type FormStatus, type FormSummary, type FormTemplate } from '../api';
import { FormBox } from '../box';
import { Link, navigate } from '../router';
import { Button, describe, EmptyState, Field, formatDate, PageHeader, useDebounced, useLoad, useSubmit } from '../ui';

export const STATUS_LABELS: Record<FormStatus, string> = { draft: 'Draft', open: 'Open', closed: 'Closed' };

export function Forms() {
  const [creating, setCreating] = useState(false);
  const [search, setSearch] = useState('');
  const q = useDebounced(search.trim());

  return (
    <>
      <PageHeader
        title="Forms"
        intro="Contact, enquiry and quote-request forms for your website."
        actions={<Button variant="primary" onClick={() => setCreating(true)}>New form</Button>}
      />
      {creating && <NewForm onCancel={() => setCreating(false)} />}
      <div class="toolbar">
        <input class="search" type="search" placeholder="Search forms" aria-label="Search forms"
               value={search} onInput={(e) => setSearch(e.currentTarget.value)} />
      </div>
      <ServerPages<FormSummary>
        of={q} row={58} problem={describe}
        load={(limit, offset) => api(`/forms?limit=${limit}&offset=${offset}${q ? `&q=${encodeURIComponent(q)}` : ''}`)}
        empty={q ? <EmptyState title="No forms match" /> : (
          <EmptyState title="No forms yet">
            <p>Press New form, and start with a ready-made one.</p>
          </EmptyState>
        )}
      >
        {(shown) => (
          <table class="table">
            <thead>
              <tr><th>Form</th><th>Status</th><th>Answers</th><th>Changed</th></tr>
            </thead>
            <tbody>
              {shown.map((form) => (
                <tr key={form.id}>
                  <td>
                    <Link href={`/forms/${form.id}`} class="row-link"><strong>{form.name}</strong></Link>
                    <div class="muted small">/f/{form.slug}</div>
                  </td>
                  <td>
                    <span class={`badge badge--${form.status}`}>{STATUS_LABELS[form.status]}</span>
                    {form.unpublished_changes && form.published_version !== null && <div class="muted small">Changes not published</div>}
                  </td>
                  <td>
                    <Link href={`/forms/${form.id}/submissions`}>{form.submissions ?? 0}</Link>
                    {form.new_submissions ? <span class="badge badge--accent">{form.new_submissions} new</span> : null}
                  </td>
                  <td>{formatDate(form.updated_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </ServerPages>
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
    <FormBox title="New form" intro="Pick one to start from. You can change everything." action="Make it" busy={busy} error={error} onSubmit={onSubmit} onClose={onCancel}>
      <Field label="Name" value={name} onValue={setName} placeholder="e.g. Website enquiry" required hint="Only you see this." />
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
    </FormBox>
  );
}
