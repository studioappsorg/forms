/** Install-wide settings: the business, and (for owners) API keys. */

import { Pages, Tabs, type Tab } from '@studioapps/ui';
import { useEffect, useState } from 'preact/hooks';
import { api, type ApiKey, type Settings } from '../api';
import { ask, FormBox } from '../box';
import { HUB, href, usePath } from '../router';
import { sidesChanged } from '../sides';
import { useSession } from '../session';
import { SendingCard } from './SendingCard';
import { CaptchaCard, PrivacyCard } from './PrivacyCards';
import { StudioAppsCard } from './StudioApps';
import {
  Button, Checkbox, CopyText, describe, Field, formatDate, Loading, Notice, PageHeader, useLoad, useSubmit,
} from '../ui';

export function SettingsPage() {
  const { session } = useSession();
  const path = usePath();
  const [settings, load] = useLoad(() => api<Settings>('/settings'));
  const reload = () => { load(); sidesChanged(); };
  if (settings.state !== 'ready') return <Loading result={settings}>{() => null}</Loading>;
  const props = { settings: settings.data, onSaved: reload };
  const tabs: Tab[] = [
    ['/settings', 'Business', () => <BusinessCard {...props} />],
    // Behind StudioHub, email is set up there, once for every app.
    ...(HUB ? [] : [['/settings/email', 'Email', () => <SendingCard {...props} />] satisfies Tab]),
    ['/settings/apps', 'Studio Apps', () => <StudioAppsCard {...props} />],
    ['/settings/privacy', 'Privacy requests', () => <PrivacyCard />],
    ['/settings/captcha', 'Captcha', () => <CaptchaCard {...props} />],
    ...(session.user.role === 'owner' ? [['/settings/keys', 'API keys', () => <ApiKeysCard />] satisfies Tab] : []),
  ];
  return (
    <>
      <PageHeader title="Settings" />
      <Tabs label="Settings" tabs={tabs} address={path} />
    </>
  );
}

function BusinessCard({ settings, onSaved }: { settings: Settings; onSaved: () => void }) {
  const [name, setName] = useState(settings.business.name);
  const [zone, setZone] = useState(settings.business.time_zone);
  const [saved, setSaved] = useState(false);
  useEffect(() => setSaved(false), [name, zone]);
  const { busy, error, onSubmit } = useSubmit(async () => {
    await api('/settings/business', 'PATCH', { name, time_zone: zone });
    setSaved(true);
    onSaved();
  });
  return (
    <form class="card form-card" onSubmit={onSubmit}>
      <h2>Your business</h2>
      {error && <Notice tone="error">{error}</Notice>}
      {saved && <Notice tone="success">Saved.</Notice>}
      <div class="form-grid">
        <Field label="Business name" value={name} onValue={setName} hint="Shown on your hosted form pages and in emails." />
        <Field label="Time zone" value={zone} onValue={setZone} hint="For dates in the inbox and emails, e.g. Australia/Perth." />
      </div>
      <p class="hint">This install's address: <code>{settings.base_url}</code></p>
      <div class="actions">
        <Button type="submit" variant="primary" busy={busy}>Save</Button>
      </div>
    </form>
  );
}

function ApiKeysCard() {
  const [keys, reload] = useLoad(() => api<{ data: ApiKey[] }>('/keys'));
  const [adding, setAdding] = useState(false);
  const [created, setCreated] = useState<ApiKey | null>(null);
  const [error, setError] = useState<string | null>(null);
  const revoke = async (key: ApiKey) => {
    if (!(await ask(`Turn off “${key.name}”?`, 'Turn it off', 'Anything using this key stops working straight away.'))) return;
    setError(null);
    try {
      await api(`/keys/${key.id}`, 'DELETE');
      reload();
    } catch (e) {
      setError(describe(e));
    }
  };
  return (
    <section class="card form-card">
      <div class="card__head">
        <h2>API keys</h2>
        <Button onClick={() => setAdding(true)}>New key</Button>
      </div>
      <p class="hint">For scripts and other Studio apps. Send a key as <code>Authorization: Bearer &lt;key&gt;</code>. <a href={href('/api/docs')}>API reference</a></p>
      {error && <Notice tone="error">{error}</Notice>}
      {created?.token && (
        <Notice tone="success">
          Key made. Copy it now: it won't be shown again.<br /><CopyText text={created.token} />
        </Notice>
      )}
      {adding && <NewKey onClose={() => setAdding(false)} onMade={(key) => { setAdding(false); setCreated(key); reload(); }} />}
      <Loading result={keys}>
        {() => keys.state === 'ready' && (keys.data.data.length ? (
          <Pages items={keys.data.data} row={50}>{(shown) => (
            <table class="table table--plain">
              <thead><tr><th>Name</th><th>Key</th><th>Access</th><th>Last used</th><th aria-label="Actions" /></tr></thead>
              <tbody>
                {shown.map((key) => (
                  <tr key={key.id}>
                    <td>{key.name}</td>
                    <td><code>{key.prefix}…</code></td>
                    <td>{key.scopes.includes('write') ? 'Read and write' : 'Read only'}</td>
                    <td>{key.revoked_at ? <span class="badge badge--bad">Off</span> : formatDate(key.last_used_at)}</td>
                    <td class="table__actions">
                      {!key.revoked_at && <span class="row-actions"><Button variant="danger" onClick={() => void revoke(key)}>Turn off</Button></span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}</Pages>
        ) : <p class="muted small">No keys yet.</p>)}
      </Loading>
    </section>
  );
}

function NewKey({ onClose, onMade }: { onClose: () => void; onMade: (key: ApiKey) => void }) {
  const [name, setName] = useState('');
  const [write, setWrite] = useState(true);
  const { busy, error, onSubmit } = useSubmit(async () => {
    onMade(await api<ApiKey>('/keys', 'POST', { name, scopes: write ? ['read', 'write'] : ['read'] }));
  });
  return (
    <FormBox title="New key" action="Make it" busy={busy} error={error} onSubmit={onSubmit} onClose={onClose}>
      <Field label="What it's for" value={name} onValue={setName} placeholder="e.g. Ledger" required />
      <Checkbox label="Can make changes" checked={write} onChecked={setWrite} hint="Off: it can only look." />
    </FormBox>
  );
}
