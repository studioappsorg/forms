/** Sharing a form: its link, whether it's taking answers, its address and its versions. */

import { useState } from 'preact/hooks';
import { api, type Form, type FormVersion } from '../api';
import { Link } from '../router';
import { Button, CopyText, describe, Field, formatDate, Loading, Notice, PageHeader, useLoad, useSubmit } from '../ui';
import { FormPage } from './FormPage';

export function FormShare({ formId }: { formId: string }) {
  return (
    <FormPage formId={formId} tab="share">
      {(form, reload) => <Share form={form} reload={reload} />}
    </FormPage>
  );
}

function Share({ form, reload }: { form: Form; reload: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const act = async (path: string) => {
    setBusy(true);
    setError(null);
    try {
      await api(`/forms/${form.id}/${path}`, 'POST');
      reload();
    } catch (e) {
      setError(describe(e));
    } finally {
      setBusy(false);
    }
  };

  if (form.published_version === null) {
    return (
      <>
        <PageHeader title="Share" />
        <div class="empty">
          <h2>Not published yet</h2>
          <p>Publish the form from the builder to get its link.</p>
          <p style={{ marginTop: '14px' }}><Link href={`/forms/${form.id}`} class="btn btn--primary">Go to the builder</Link></p>
        </div>
      </>
    );
  }

  return (
    <>
      <PageHeader title="Share" intro="Send people the link, or put the form on your website." />
      {error && <Notice tone="error">{error}</Notice>}
      <div class="settings">
        <section class="card form-card">
          <h2>Link</h2>
          <p><CopyText text={form.url} /></p>
          <div class="actions">
            <a class="btn btn--plain" href={form.url} target="_blank" rel="noopener">Open the form ↗</a>
          </div>
        </section>

        <section class="card form-card">
          <h2>Taking answers</h2>
          {form.status === 'open' ? (
            <>
              <p><span class="badge badge--open">Open</span> People can send the form.</p>
              <div class="actions"><Button busy={busy} onClick={() => void act('close')}>Close the form</Button></div>
            </>
          ) : (
            <>
              <p><span class="badge badge--closed">Closed</span> Visitors see that the form isn't taking answers.</p>
              <div class="actions"><Button variant="primary" busy={busy} onClick={() => void act('open')}>Open the form</Button></div>
            </>
          )}
          <p class="hint">
            Published version {form.published_version}, {formatDate(form.published_at)}{form.published_by ? ` by ${form.published_by}` : ''}.
            {form.unpublished_changes && <> The builder has changes that aren't published yet.</>}
          </p>
        </section>

        <EmbedCard form={form} />
        <AddressCard form={form} onSaved={reload} />
        <VersionsCard formId={form.id} />
      </div>
    </>
  );
}

function AddressCard({ form, onSaved }: { form: Form; onSaved: () => void }) {
  const [slug, setSlug] = useState(form.slug);
  const { busy, error, onSubmit } = useSubmit(async () => {
    await api(`/forms/${form.id}`, 'PATCH', { slug });
    onSaved();
  });
  const base = form.url.slice(0, form.url.length - form.slug.length);
  return (
    <form class="card form-card" onSubmit={onSubmit}>
      <h2>Address</h2>
      {error && <Notice tone="error">{error}</Notice>}
      <Field label={`${base}…`} value={slug} onValue={(v) => setSlug(v.toLowerCase())}
             hint="Lower-case letters, digits and hyphens. Links already shared stop working if you change it." />
      <div class="actions"><Button type="submit" busy={busy} disabled={slug === form.slug}>Change address</Button></div>
    </form>
  );
}

function VersionsCard({ formId }: { formId: string }) {
  const [versions] = useLoad(() => api<{ data: FormVersion[] }>(`/forms/${formId}/versions`), [formId]);
  return (
    <section class="card form-card">
      <h2>Published versions</h2>
      <p class="hint">Each answer is kept with the version it was sent from, so changing the form never changes what people said.</p>
      <Loading result={versions}>
        {() => versions.state === 'ready' && (
          <table class="table table--plain">
            <thead><tr><th>Version</th><th>Published</th><th>By</th><th>Answers</th></tr></thead>
            <tbody>
              {versions.data.data.map((v) => (
                <tr key={v.version}>
                  <td>{v.version}</td>
                  <td>{formatDate(v.published_at)}</td>
                  <td>{v.published_by || '—'}</td>
                  <td>{v.submissions}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Loading>
    </section>
  );
}

function EmbedCard({ form }: { form: Form }) {
  const base = form.url.slice(0, form.url.length - `/f/${form.slug}`.length);
  const script = `<script src="${base}/embed/${form.slug}.js" async></script>`;
  const iframe = `<iframe src="${form.url}?embed=1" title="${form.definition.title.replace(/"/g, '&quot;')}" style="width:100%;height:700px;border:0"></iframe>`;
  const hidden = form.definition.fields.find((f) => f.type === 'hidden');
  return (
    <section class="card form-card">
      <h2>Put it on your website</h2>
      <div class="embed-code">
        <strong>Script (best)</strong>
        <p class="hint">Paste this where the form should appear. It always fits the form, so there's no inner scrollbar, and your page's background shows through. Works in WordPress (a Custom HTML block), Kirby and plain HTML.</p>
        <textarea class="code" rows={2} readOnly value={script} onFocus={(e) => e.currentTarget.select()} />
        <div><CopyButton text={script} /></div>
      </div>
      <div class="embed-code">
        <strong>Frame</strong>
        <p class="hint">For website builders that remove scripts. Set the height to suit the form.</p>
        <textarea class="code" rows={3} readOnly value={iframe} onFocus={(e) => e.currentTarget.select()} />
        <div><CopyButton text={iframe} /></div>
      </div>
      <p class="hint">
        Fill in answers from the page's address: <code>{form.url}?{hidden ? `${hidden.key}=newsletter` : 'name=Ann'}</code>.
        The script passes on the address of the page it's on, so the same works for embeds.
      </p>
    </section>
  );
}

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <Button onClick={() => void navigator.clipboard?.writeText(text).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500); })}>
      {copied ? 'Copied' : 'Copy'}
    </Button>
  );
}
