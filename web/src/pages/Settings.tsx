/** Install-wide settings: the business, and (for owners) API keys. */

import { useEffect, useState } from 'preact/hooks';
import { api, type ApiKey, type Settings } from '../api';
import { useSession } from '../session';
import { SendingCard } from './SendingCard';
import { CaptchaCard, PrivacyCard } from './PrivacyCards';
import { StudioAppsCard } from './StudioApps';
import {
  Button, Checkbox, CopyText, describe, Field, formatDate, Loading, Notice, PageHeader, useLoad, useSubmit,
} from '../ui';

export function SettingsPage() {
  const { session } = useSession();
  const [settings, reload] = useLoad(() => api<Settings>('/settings'));
  return (
    <>
      <PageHeader title="Settings" intro="How FormStudio works for your business." />
      <Loading result={settings}>
        {() => settings.state === 'ready' && (
          <div class="settings">
            <BusinessCard settings={settings.data} onSaved={reload} />
            <SendingCard settings={settings.data} onSaved={reload} />
            <StudioAppsCard settings={settings.data} onSaved={reload} />
            <PrivacyCard />
            <CaptchaCard settings={settings.data} onSaved={reload} />
            {session.user.role === 'owner' && <ApiKeysCard />}
          </div>
        )}
      </Loading>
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
  const [name, setName] = useState('');
  const [write, setWrite] = useState(true);
  const [created, setCreated] = useState<ApiKey | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { busy, error: createError, onSubmit } = useSubmit(async () => {
    const key = await api<ApiKey>('/keys', 'POST', { name, scopes: write ? ['read', 'write'] : ['read'] });
    setCreated(key);
    setName('');
    reload();
  });
  const revoke = async (key: ApiKey) => {
    if (!confirm(`Revoke “${key.name}”? Anything using it stops working straight away.`)) return;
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
      <h2>API keys</h2>
      <p class="hint">For scripts and other Studio apps. Send a key as <code>Authorization: Bearer &lt;key&gt;</code>. API reference: <a href="/api/docs">/api/docs</a>.</p>
      {error && <Notice tone="error">{error}</Notice>}
      {created?.token && (
        <Notice tone="success">
          Key created. Copy it now: it won't be shown again.<br /><CopyText text={created.token} />
        </Notice>
      )}
      <Loading result={keys}>
        {() => keys.state === 'ready' && (keys.data.data.length ? (
          <table class="table table--plain">
            <thead><tr><th>Name</th><th>Key</th><th>Access</th><th>Last used</th><th aria-label="Actions" /></tr></thead>
            <tbody>
              {keys.data.data.map((key) => (
                <tr key={key.id}>
                  <td>{key.name}</td>
                  <td><code>{key.prefix}…</code></td>
                  <td>{key.scopes.includes('write') ? 'Read and write' : 'Read only'}</td>
                  <td>{key.revoked_at ? <span class="badge badge--bad">Revoked</span> : formatDate(key.last_used_at)}</td>
                  <td class="table__actions">
                    {!key.revoked_at && <Button variant="danger" onClick={() => void revoke(key)}>Revoke</Button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : <p class="muted small">No API keys yet.</p>)}
      </Loading>
      <form class="form" onSubmit={onSubmit}>
        {createError && <Notice tone="error">{createError}</Notice>}
        <div class="form-grid">
          <Field label="New key's name" value={name} onValue={setName} placeholder="e.g. LedgerStudio" required />
          <div class="field">
            <span>Access</span>
            <Checkbox label="Can make changes" checked={write} onChecked={setWrite} hint="Off: read only." />
          </div>
        </div>
        <div class="actions"><Button type="submit" busy={busy}>Create key</Button></div>
      </form>
    </section>
  );
}
