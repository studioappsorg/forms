/** Sharing a form: its link, whether it's taking answers, its address and its versions. */

import { Pages, Tabs } from '@studioapps/ui';
import { useState } from 'preact/hooks';
import { api, type Form, type FormVersion } from '../api';
import { Link } from '../router';
import { Button, describe, Field, formatDate, Loading, Notice, useLoad, useSubmit } from '../ui';

export function FormShare({ form, path, reload }: { form: Form; path: string; reload: () => void }) {
  if (form.published_version === null) {
    return (
      <div class="empty">
        <h2>Not published yet</h2>
        <p>Publish the form to get its link.</p>
        <p style={{ marginTop: '14px' }}><Link href={`/forms/${form.id}`} class="btn btn--primary">Go and publish it</Link></p>
      </div>
    );
  }
  const base = `/forms/${form.id}/share`;
  return (
    <Tabs label="Share" address={path} tabs={[
      [base, 'Link', () => <LinkCards form={form} reload={reload} />],
      [`${base}/website`, 'Your website', () => <EmbedCard form={form} />],
      [`${base}/address`, 'Address', () => <AddressCard form={form} onSaved={reload} />],
      [`${base}/versions`, 'Versions', () => <VersionsCard formId={form.id} />],
    ]} />
  );
}

function LinkCards({ form, reload }: { form: Form; reload: () => void }) {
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
  return (
    <>
      {error && <Notice tone="error">{error}</Notice>}
      <section class="card form-card">
        <h2>Your form's link</h2>
        <p class="share-link"><code>{form.url}</code></p>
        <div class="actions">
          <CopyButton text={form.url} primary />
          <a class="btn btn--plain" href={form.url} target="_blank" rel="noopener">Open the form ↗</a>
        </div>
      </section>
      <section class="card form-card">
        <h2>Taking answers</h2>
        {form.status === 'open'
          ? <p><span class="badge badge--open">Open</span> People can send the form.</p>
          : <p><span class="badge badge--closed">Closed</span> Visitors see that the form isn't taking answers.</p>}
        <div class="actions">
          {form.status === 'open'
            ? <Button busy={busy} onClick={() => void act('close')}>Close the form</Button>
            : <Button variant="primary" busy={busy} onClick={() => void act('open')}>Take answers again</Button>}
        </div>
        {form.unpublished_changes && <p class="hint">You've made changes that aren't published yet. <Link href={`/forms/${form.id}`}>Go and publish them</Link></p>}
      </section>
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
          <Pages items={versions.data.data} row={38}>{(shown) => (
          <table class="table table--plain">
            <thead><tr><th>Version</th><th>Published</th><th>By</th><th>Answers</th></tr></thead>
            <tbody>
              {shown.map((v) => (
                <tr key={v.version}>
                  <td>{v.version}</td>
                  <td>{formatDate(v.published_at)}</td>
                  <td>{v.published_by || '—'}</td>
                  <td>{v.submissions}</td>
                </tr>
              ))}
            </tbody>
          </table>
          )}</Pages>
        )}
      </Loading>
    </section>
  );
}

function EmbedCard({ form }: { form: Form }) {
  const [way, setWay] = useState<'script' | 'frame'>('script');
  const base = form.url.slice(0, form.url.length - `/f/${form.slug}`.length);
  const script = `<script src="${base}/embed/${form.slug}.js" async></script>`;
  const iframe = `<iframe src="${form.url}?embed=1" title="${form.definition.title.replace(/"/g, '&quot;')}" style="width:100%;height:700px;border:0"></iframe>`;
  const hidden = form.definition.fields.find((f) => f.type === 'hidden');
  const code = way === 'script' ? script : iframe;
  return (
    <section class="card form-card">
      <h2>Put it on your website</h2>
      <div class="segmented" role="group" aria-label="Which code">
        <button type="button" class={way === 'script' ? 'is-active' : ''} aria-pressed={way === 'script'} onClick={() => setWay('script')}>Usual way</button>
        <button type="button" class={way === 'frame' ? 'is-active' : ''} aria-pressed={way === 'frame'} onClick={() => setWay('frame')}>If that doesn't work</button>
      </div>
      <p class="hint">
        {way === 'script'
          ? 'Paste this where the form should appear. It fits itself to your page. Works in WordPress (a Custom HTML block), Kirby and plain HTML.'
          : 'For website builders that remove scripts. Change 700px if the form needs more or less height.'}
      </p>
      <textarea class="code" rows={3} readOnly aria-label="The code to paste" value={code} onFocus={(e) => e.currentTarget.select()} />
      <div class="actions"><CopyButton key={way} text={code} primary /></div>
      <details>
        <summary class="hint">For web designers</summary>
        <p class="hint">
          Fill in answers from the page's address: <code>{form.url}?{hidden ? `${hidden.key}=newsletter` : 'name=Ann'}</code>.
          The script passes on the address of the page it's on, so the same works there.
        </p>
      </details>
    </section>
  );
}

function CopyButton({ text, primary }: { text: string; primary?: boolean }) {
  const [copied, setCopied] = useState(false);
  return (
    <Button variant={primary ? 'primary' : 'plain'} onClick={() => void navigator.clipboard?.writeText(text).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500); })}>
      {copied ? 'Copied' : 'Copy'}
    </Button>
  );
}
