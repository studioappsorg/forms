/** Settings → Studio Apps: connecting MailStudio and LedgerStudio. */

import { useState } from 'preact/hooks';
import { api, type Check, type Settings } from '../api';
import { Button, describe, Field, Notice, useSubmit } from '../ui';

const APPS = [
  ['mailstudio', 'MailStudio', 'Adds people who tick a form’s consent box to one of your lists.'],
  ['ledgerstudio', 'LedgerStudio', 'Creates a task for each answer, such as writing a quote.'],
] as const;

export function StudioAppsCard({ settings, onSaved }: { settings: Settings; onSaved: () => void }) {
  return (
    <section class="card form-card">
      <h2>Studio Apps</h2>
      <p class="hint">
        Connect your other Studio apps, then choose in each form's settings what happens with its answers. In the other
        app, create an API key with write access for FormStudio.
      </p>
      {APPS.map(([key, label, note]) => (
        <AppForm key={key} app={key} label={label} note={note} current={settings[key]} onSaved={onSaved} />
      ))}
    </section>
  );
}

function AppForm({ app, label, note, current, onSaved }: {
  app: 'mailstudio' | 'ledgerstudio'; label: string; note: string;
  current: { url: string; api_key_set: boolean }; onSaved: () => void;
}) {
  const [url, setUrl] = useState(current.url);
  const [key, setKey] = useState('');
  const [check, setCheck] = useState<Check | null>(null);
  const [checking, setChecking] = useState(false);
  const { busy, error, onSubmit } = useSubmit(async () => {
    await api(`/settings/${app}`, 'PATCH', { url, api_key: key || null });
    setKey('');
    onSaved();
    await runCheck();
  });
  const runCheck = async () => {
    setChecking(true);
    try {
      setCheck(await api<Check>(`/integrations/${app}/check`, 'POST'));
    } catch (e) {
      setCheck({ ok: false, message: describe(e), checked_at: '' });
    } finally {
      setChecking(false);
    }
  };
  return (
    <form class="inset" onSubmit={onSubmit}>
      <div><strong>{label}</strong> <span class="muted small">{note}</span></div>
      {error && <Notice tone="error">{error}</Notice>}
      <div class="form-grid">
        <Field label="Address" type="url" value={url} onValue={setUrl} placeholder={`https://${app === 'mailstudio' ? 'mail' : 'books'}.yourbusiness.com`} />
        <Field label="API key" type="password" value={key} onValue={setKey} autoComplete="off"
               hint={current.api_key_set ? 'Saved. Leave empty to keep it.' : undefined} />
      </div>
      <div class="actions">
        <Button type="submit" busy={busy}>Save and check</Button>
        {current.api_key_set && <Button busy={checking} onClick={() => void runCheck()}>Check again</Button>}
      </div>
      {check && <Notice tone={check.ok ? 'success' : 'error'}>{check.message}</Notice>}
    </form>
  );
}
