/**
 * Settings → Sending email: who emails come from, which service sends them, a connection
 * check and a test email. The same services as Campaign, so one account can serve both.
 */

import { Steps } from '@studioapps/ui';
import { useEffect, useState } from 'preact/hooks';
import { api, type ProviderName, type SendingStatus, type Settings } from '../api';
import { useSession } from '../session';
import { Button, describe, Field, Notice, Select, useLoad, useSubmit } from '../ui';

const PROVIDERS: Array<[ProviderName, string, string]> = [
  ['postmark', 'Postmark', 'Fast, reliable transactional email'],
  ['mailgun', 'Mailgun', 'Email API, US or EU region'],
  ['smtp2go', 'SMTP2GO', 'Email API with an Australian team'],
  ['authsmtp', 'AuthSMTP', 'SMTP relay'],
  ['smtp', 'SMTP server', "Your email host's, or Mailpit for testing"],
];

export function SendingCard({ settings, onSaved }: { settings: Settings; onSaved: () => void }) {
  const { session } = useSession();
  const [status, reloadStatus] = useLoad(() => api<SendingStatus>('/sending'));
  const [fromName, setFromName] = useState(settings.sender.from_name);
  const [fromEmail, setFromEmail] = useState(settings.sender.from_email ?? '');
  const [replyTo, setReplyTo] = useState(settings.sender.reply_to ?? '');
  const [provider, setProvider] = useState<ProviderName | ''>(settings.provider.active);
  // Secrets are never sent back: an empty box keeps what's saved.
  const [secret, setSecret] = useState('');
  const [stream, setStream] = useState(settings.postmark.message_stream);
  const [domain, setDomain] = useState(settings.mailgun.domain);
  const [region, setRegion] = useState(settings.mailgun.region);
  const [host, setHost] = useState(settings.relay.host || (provider === 'authsmtp' ? 'mail.authsmtp.com' : ''));
  const [port, setPort] = useState(String(settings.relay.port));
  const [username, setUsername] = useState(settings.relay.username);
  const [security, setSecurity] = useState(settings.relay.security);
  const [saved, setSaved] = useState(false);
  const [step, setStep] = useState(0);
  const [checking, setChecking] = useState(false);
  const [check, setCheck] = useState<{ ok: boolean; message: string } | null>(null);
  const [testTo, setTestTo] = useState(session.user.email);
  const [testResult, setTestResult] = useState<{ ok: boolean; message: string } | null>(null);
  const [testing, setTesting] = useState(false);

  useEffect(() => setSaved(false), [fromName, fromEmail, replyTo, provider, secret, stream, domain, region, host, port, username, security]);
  useEffect(() => {
    if (provider === 'authsmtp' && !host) setHost('mail.authsmtp.com');
  }, [provider]);

  const secretSet = provider === 'postmark' ? settings.postmark.server_token_set
    : provider === 'mailgun' ? settings.mailgun.api_key_set
    : provider === 'smtp2go' ? settings.smtp2go.api_key_set
    : settings.relay.password_set;

  const { busy, error, onSubmit } = useSubmit(async () => {
    await api('/settings/sender', 'PATCH', { from_name: fromName, from_email: fromEmail || null, reply_to: replyTo || null });
    await api('/settings/provider', 'PATCH', { active: provider });
    const keep = secret ? undefined : null;
    if (provider === 'postmark') await api('/settings/postmark', 'PATCH', { server_token: secret || keep, message_stream: stream });
    if (provider === 'mailgun') await api('/settings/mailgun', 'PATCH', { api_key: secret || keep, domain, region });
    if (provider === 'smtp2go') await api('/settings/smtp2go', 'PATCH', { api_key: secret || keep });
    if (provider === 'authsmtp' || provider === 'smtp') {
      await api('/settings/relay', 'PATCH', { host, port: Number(port) || 587, username, password: secret || keep, security });
    }
    setSecret('');
    setSaved(true);
    setCheck(null);
    onSaved();
    reloadStatus();
  });

  const runCheck = async () => {
    setChecking(true);
    try {
      setCheck(await api<{ ok: boolean; message: string }>('/sending/check', 'POST'));
      reloadStatus();
    } catch (e) {
      setCheck({ ok: false, message: describe(e) });
    } finally {
      setChecking(false);
    }
  };
  const sendTest = async () => {
    setTesting(true);
    setTestResult(null);
    try {
      await api('/sending/test', 'POST', { to: testTo });
      setTestResult({ ok: true, message: `Sent to ${testTo}. Check that inbox (and its spam folder).` });
    } catch (e) {
      setTestResult({ ok: false, message: describe(e) });
    } finally {
      setTesting(false);
    }
  };

  const secretLabel = provider === 'postmark' ? 'Server API token' : provider === 'authsmtp' || provider === 'smtp' ? 'Password' : 'API key';

  return (
    <form class="card form-card" onSubmit={onSubmit}>
      <h2>Sending email</h2>
      <p class="hint">Forms emails you about new answers, and can send people a reply. If you use Campaign, the same account and details work here.</p>
      {status.state === 'ready' && status.data.through_hub && (
        <Notice tone="success">Emails go through StudioHub, with your business's sending setup there. Nothing to set up here.</Notice>
      )}
      {status.state === 'ready' && !status.data.ready && (
        <Notice tone="error">{status.data.problems.join(' ')}</Notice>
      )}
      {status.state === 'ready' && status.data.unsent > 0 && (
        <Notice tone="error">{status.data.unsent} email{status.data.unsent === 1 ? " hasn't" : "s haven't"} gone out yet. Each answer shows what happened.</Notice>
      )}
      {error && <Notice tone="error">{error}</Notice>}
      {saved && <Notice tone="success">Saved.</Notice>}

      <Steps label="Sending email" steps={['Who it\'s from', 'Email service', 'Test it']} at={step} onStep={setStep} />

      <div class="form" hidden={step !== 0}>
      <div class="form-grid">
        <Field label="From name" value={fromName} onValue={setFromName} placeholder="Hilltop Bakery" />
        <Field label="From address" type="email" value={fromEmail} onValue={setFromEmail} placeholder="hello@hilltopbakery.com.au"
               hint="On a domain your email service lets you send from." />
      </div>
      <Field label="Replies to auto-replies go to" type="email" value={replyTo} onValue={setReplyTo}
             hint="Optional. Notifications to you are set to reply to the person who sent the form." />

      </div>

      <div class="form" hidden={step !== 1}>
      <fieldset class="consent">
        <legend>Email service</legend>
        <div class="presets providers">
          {PROVIDERS.map(([value, label, note]) => (
            <button key={value} type="button" class={`preset${provider === value ? ' is-active' : ''}`} aria-pressed={provider === value}
                    onClick={() => { setProvider(value); setSecret(''); }}>
              <strong>{label}</strong>
              <small>{note}</small>
            </button>
          ))}
        </div>
      </fieldset>

      {provider === 'postmark' && (
        <Field label="Message stream" value={stream} onValue={setStream} hint="A Transactional stream. Postmark's default is “outbound”." />
      )}
      {provider === 'mailgun' && (
        <div class="form-grid">
          <Field label="Sending domain" value={domain} onValue={setDomain} placeholder="mg.yourbusiness.com" />
          <Select label="Region" value={region} onValue={(v) => setRegion(v as 'us' | 'eu')} options={[['us', 'US'], ['eu', 'EU']]} />
        </div>
      )}
      {(provider === 'authsmtp' || provider === 'smtp') && (
        <>
          <div class="form-grid">
            <Field label="Server" value={host} onValue={setHost} placeholder="smtp.yourhost.com" />
            <Field label="Port" type="number" value={port} onValue={setPort} />
          </div>
          <div class="form-grid">
            <Field label="Username" value={username} onValue={setUsername} />
            <Select label="Security" value={security} onValue={(v) => setSecurity(v as typeof security)}
                    options={[['starttls', 'STARTTLS (port 587)'], ['tls', 'TLS (port 465)'], ['none', 'None (testing only)']]} />
          </div>
        </>
      )}
      {provider && (
        <Field label={secretLabel} type="password" value={secret} onValue={setSecret} autoComplete="off"
               hint={secretSet ? 'Saved. Leave empty to keep it.' : provider === 'smtp' ? 'Leave empty if the server needs no login.' : undefined} />
      )}

      </div>

      {step < 2 && (
        <div class="actions">
          <Button type="submit" variant="primary" busy={busy}>Save</Button>
          <Button onClick={() => setStep(step + 1)}>Next</Button>
        </div>
      )}

      {step === 2 && !provider && <p class="muted">Choose an email service first.</p>}
      {step === 2 && provider && (
        <>
          <p class="hint">Save first, then check that it works.</p>
          <div class="actions"><Button busy={checking} onClick={() => void runCheck()}>Check the connection</Button></div>
          {check && <Notice tone={check.ok ? 'success' : 'error'}>{check.message}</Notice>}
          <div class="form-grid">
            <Field label="Send a test email to" type="email" value={testTo} onValue={setTestTo} />
            <div class="field field--end"><Button busy={testing} onClick={() => void sendTest()}>Send test</Button></div>
          </div>
          {testResult && <Notice tone={testResult.ok ? 'success' : 'error'}>{testResult.message}</Notice>}
        </>
      )}
    </form>
  );
}
