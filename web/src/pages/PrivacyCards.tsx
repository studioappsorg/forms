/** Settings → Captcha (opt-in) and Privacy requests (find, export or erase someone's answers). */

import { useState } from 'preact/hooks';
import { api, apiUrl, type Settings } from '../api';
import { ask } from '../box';
import { Button, count, describe, Field, Notice, Select, useSubmit } from '../ui';

export function CaptchaCard({ settings, onSaved }: { settings: Settings; onSaved: () => void }) {
  const [provider, setProvider] = useState(settings.captcha.provider);
  const [siteKey, setSiteKey] = useState(settings.captcha.site_key);
  const [secret, setSecret] = useState('');
  const [saved, setSaved] = useState(false);
  const { busy, error, onSubmit } = useSubmit(async () => {
    await api('/settings/captcha', 'PATCH', { provider, site_key: siteKey, secret: secret || null });
    setSecret('');
    setSaved(true);
    onSaved();
  });
  return (
    <form class="card form-card" onSubmit={onSubmit}>
      <h2>Captcha (optional)</h2>
      <p class="hint">
        Most forms never need one: every form already has quiet spam checks, and each form can add an invisible
        puzzle. If spam still gets through, set up Cloudflare Turnstile or hCaptcha here, then turn it on in that
        form's settings. Both load a script from that company when the form is shown.
      </p>
      {error && <Notice tone="error">{error}</Notice>}
      {saved && <Notice tone="success">Saved.</Notice>}
      <Select label="Service" value={provider} onValue={(v) => { setProvider(v as typeof provider); setSaved(false); }}
              options={[['', 'None'], ['turnstile', 'Cloudflare Turnstile'], ['hcaptcha', 'hCaptcha']]} />
      {provider && (
        <div class="form-grid">
          <Field label="Site key" value={siteKey} onValue={setSiteKey} />
          <Field label="Secret key" type="password" value={secret} onValue={setSecret} autoComplete="off"
                 hint={settings.captcha.secret_set ? 'Saved. Leave empty to keep it.' : undefined} />
        </div>
      )}
      <div class="actions"><Button type="submit" variant="primary" busy={busy}>Save</Button></div>
    </form>
  );
}

interface Found {
  email: string;
  answers: number;
  forms: Record<string, number>;
}

export function PrivacyCard() {
  const [email, setEmail] = useState('');
  const [found, setFound] = useState<Found | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { busy, error: searchError, onSubmit } = useSubmit(async () => {
    setDone(null);
    setFound(await api<Found>(`/privacy/search?email=${encodeURIComponent(email)}`));
  });
  const erase = async () => {
    if (!found) return;
    if (!(await ask(`Delete everything from ${found.email}?`, 'Delete it all', `${count(found.answers, 'answer')}, with notes and consent records, will be gone for good.`))) return;
    try {
      const result = await api<{ deleted: number }>('/privacy/erase', 'POST', { email: found.email });
      setDone(`Deleted ${result.deleted} answer${result.deleted === 1 ? '' : 's'}.`);
      setFound(null);
    } catch (e) {
      setError(describe(e));
    }
  };
  return (
    <section class="card form-card">
      <h2>Privacy requests</h2>
      <p class="hint">When someone asks what you hold about them, or asks you to delete it. This finds their address in every form's answers.</p>
      {(error || searchError) && <Notice tone="error">{error || searchError}</Notice>}
      {done && <Notice tone="success">{done}</Notice>}
      <form class="toolbar" onSubmit={onSubmit}>
        <Field label="Their email address" type="email" value={email} onValue={setEmail} required />
        <Button type="submit" busy={busy}>Find</Button>
      </form>
      {found && (
        found.answers === 0 ? <p class="muted">No answers hold {found.email}.</p> : (
          <div class="inset">
            <p><strong>{found.answers} answer{found.answers === 1 ? '' : 's'}</strong> hold {found.email}:{' '}
              {Object.entries(found.forms).map(([name, n]) => `${name} (${n})`).join(', ')}</p>
            <div class="actions">
              <a class="btn btn--plain" href={apiUrl(`/privacy/export?email=${encodeURIComponent(found.email)}`)} download>Download a copy (JSON)</a>
              <Button variant="danger" onClick={() => void erase()}>Delete them all</Button>
            </div>
          </div>
        )
      )}
    </section>
  );
}
