/** One form's settings: who's told about new answers, and the reply people get. */

import { Tabs } from '@studioapps/ui';
import { useRef, useState } from 'preact/hooks';
import { api, type Form, type FormSettings, type SendingStatus, type Settings } from '../api';
import { ask } from '../box';
import { Link, navigate } from '../router';
import { Button, Checkbox, count, describe, Field, Loading, Notice, TextArea, useLoad, useSubmit } from '../ui';
import { RoutingCard } from './RoutingCard';

const MERGE_FIELDS: Array<[string, string]> = [
  ['{{name}}', 'Their name'],
  ['{{email}}', 'Their email'],
  ['{{form}}', "The form's title"],
  ['{{business}}', 'Your business name'],
  ['{{answers}}', 'All their answers'],
];

export function FormSettingsPage({ form, path }: { form: Form; path: string }) {
  const [settings, reload] = useLoad(() => api<FormSettings>(`/forms/${form.id}/settings`), [form.id]);
  const [sending] = useLoad(() => api<SendingStatus>('/sending'));
  const emailField = form.definition.fields.find((f) => f.contact === 'email');
  if (settings.state !== 'ready') return <Loading result={settings}>{() => null}</Loading>;
  const base = `/forms/${form.id}/settings`;
  const props = { formId: form.id, settings: settings.data, onSaved: reload };
  return (
    <>
      {sending.state === 'ready' && !sending.data.ready && (
        <Notice tone="error">
          Forms can't send email yet. {sending.data.problems.join(' ')} <Link href="/settings/email">Set up email</Link>
        </Notice>
      )}
      <Tabs label="This form's settings" address={path} tabs={[
        [base, 'Email me', () => <NotificationsCard {...props} />],
        [`${base}/reply`, 'Reply to them', () => (
          <AutoReplyCard {...props} fields={form.definition.fields.map((f) => f.key)} emailField={emailField?.label ?? null} />
        )],
        [`${base}/pass-on`, 'Pass answers on', () => <RoutingCard form={form} settings={settings.data} onSaved={reload} />],
        [`${base}/closing`, 'Closing', () => <LimitsCard {...props} />],
        [`${base}/spam`, 'Spam', () => <SpamCard {...props} />],
        [`${base}/keeping`, 'Keeping answers', () => <RetentionCard {...props} />],
        [`${base}/copy`, 'Copy or delete', () => <CopyCard form={form} />],
      ]} />
    </>
  );
}

/** Making another like it, or getting rid of it. */
function CopyCard({ form }: { form: Form }) {
  const [busy, setBusy] = useState<'copy' | 'delete' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const run = async (which: 'copy' | 'delete', action: () => Promise<string>) => {
    setBusy(which);
    setError(null);
    try {
      navigate(await action());
    } catch (e) {
      setError(describe(e));
      setBusy(null);
    }
  };
  const remove = async () => {
    const n = form.submissions ?? 0;
    if (!(await ask(`Delete “${form.name}”?`, 'Delete it', `The form${n ? ` and ${count(n, 'answer')}` : ''} will be gone for good, and its link will stop working.`))) return;
    void run('delete', async () => { await api(`/forms/${form.id}`, 'DELETE'); return '/forms'; });
  };
  return (
    <>
      {error && <Notice tone="error">{error}</Notice>}
      <section class="card form-card">
        <h2>Copy this form</h2>
        <p class="hint">Makes another with the same questions and look. Its answers aren't copied.</p>
        <div class="actions">
          <Button busy={busy === 'copy'} onClick={() => void run('copy', async () => `/forms/${(await api<Form>(`/forms/${form.id}/duplicate`, 'POST')).id}`)}>Make a copy</Button>
        </div>
      </section>
      <section class="card form-card">
        <h2>Delete this form</h2>
        <p class="hint">Deletes the form and everything people sent with it. To only stop new answers, close it under Share.</p>
        <div class="actions"><Button variant="danger" busy={busy === 'delete'} onClick={() => void remove()}>Delete this form</Button></div>
      </section>
    </>
  );
}

function useSaved() {
  const [saved, setSaved] = useState(false);
  return { saved, mark: () => { setSaved(true); setTimeout(() => setSaved(false), 2500); } };
}

function NotificationsCard({ formId, settings, onSaved }: { formId: string; settings: FormSettings; onSaved: () => void }) {
  const n = settings.notifications;
  const [enabled, setEnabled] = useState(n.enabled);
  const [to, setTo] = useState(n.to.join('\n'));
  const [subject, setSubject] = useState(n.subject);
  const { saved, mark } = useSaved();
  const { busy, error, onSubmit } = useSubmit(async () => {
    const addresses = to.split(/[\s,;]+/).map((a) => a.trim()).filter(Boolean);
    await api(`/forms/${formId}/settings`, 'PATCH', { notifications: { enabled, to: addresses, subject } });
    mark();
    onSaved();
  });
  return (
    <form class="card form-card" onSubmit={onSubmit}>
      <h2>Tell me about new answers</h2>
      {error && <Notice tone="error">{error}</Notice>}
      {saved && <Notice tone="success">Saved.</Notice>}
      <Checkbox label="Email every new answer" checked={enabled} onChecked={setEnabled}
                hint="Replying to the email replies to the person who sent the form." />
      {enabled && (
        <>
          <TextArea label="Send to" value={to} onValue={setTo} rows={2} hint="One address per line, up to 10." />
          <Field label="Subject" value={subject} onValue={setSubject} hint="{{form}} is the form's title; {{name}} is theirs." />
          {!to.trim() && <Notice tone="error">Add at least one address, or no one will be told.</Notice>}
        </>
      )}
      <div class="actions"><Button type="submit" variant="primary" busy={busy}>Save</Button></div>
    </form>
  );
}

function AutoReplyCard({ formId, settings, onSaved, fields, emailField }: {
  formId: string; settings: FormSettings; onSaved: () => void; fields: string[]; emailField: string | null;
}) {
  const a = settings.autoreply;
  const [enabled, setEnabled] = useState(a.enabled);
  const [subject, setSubject] = useState(a.subject);
  const [body, setBody] = useState(a.body);
  const [includeAnswers, setIncludeAnswers] = useState(a.include_answers);
  const bodyRef = useRef<HTMLDivElement>(null);
  const { saved, mark } = useSaved();
  const { busy, error, onSubmit } = useSubmit(async () => {
    await api(`/forms/${formId}/settings`, 'PATCH', { autoreply: { enabled, subject, body, include_answers: includeAnswers } });
    mark();
    onSaved();
  });

  const insert = (token: string) => {
    const area = bodyRef.current?.querySelector('textarea');
    if (!area) return setBody((b) => b + token);
    const start = area.selectionStart ?? body.length;
    const end = area.selectionEnd ?? start;
    setBody(body.slice(0, start) + token + body.slice(end));
    requestAnimationFrame(() => { area.focus(); area.setSelectionRange(start + token.length, start + token.length); });
  };

  return (
    <form class="card form-card" onSubmit={onSubmit}>
      <h2>Reply to the person who sent it</h2>
      {error && <Notice tone="error">{error}</Notice>}
      {saved && <Notice tone="success">Saved.</Notice>}
      <Checkbox label="Send an automatic reply" checked={enabled} onChecked={setEnabled}
                hint={emailField ? `Sent to the address in “${emailField}”.` : undefined} />
      {enabled && !emailField && (
        <Notice tone="error">
          No field is marked as their email address, so there's nowhere to send it. In the builder, choose an Email
          field and set “This answer is the contact's…” to Email address, then publish.
        </Notice>
      )}
      {enabled && (
        <>
          <Field label="Subject" value={subject} onValue={setSubject} />
          <div ref={bodyRef}>
            <TextArea label="Message" value={body} onValue={setBody} rows={5}
                      hint="Markdown: **bold**, *italic*, [link](https://…). Whatever they typed is shown exactly as typed." />
          </div>
          <div class="merge-fields">
            <span class="muted small">Insert:</span>
            {MERGE_FIELDS.map(([token, label]) => (
              <button key={token} type="button" class="chip" onClick={() => insert(token)} title={token}>{label}</button>
            ))}
            <select class="merge-menu" value="" aria-label="Insert an answer"
                    onChange={(e) => { if (e.currentTarget.value) insert(`{{${e.currentTarget.value}}}`); e.currentTarget.value = ''; }}>
              <option value="">One answer…</option>
              {fields.map((key) => <option key={key} value={key}>{key}</option>)}
            </select>
          </div>
          <Checkbox label="Add a copy of their answers" checked={includeAnswers} onChecked={setIncludeAnswers}
                    hint="Below your message (unless it already has {{answers}})." />
        </>
      )}
      <div class="actions"><Button type="submit" variant="primary" busy={busy}>Save</Button></div>
    </form>
  );
}

function SpamCard({ formId, settings, onSaved }: { formId: string; settings: FormSettings; onSaved: () => void }) {
  const [challenge, setChallenge] = useState(settings.spam.challenge);
  const [captcha] = useLoad(() => api<Settings>('/settings').then((s) => s.captcha));
  const { saved, mark } = useSaved();
  const { busy, error, onSubmit } = useSubmit(async () => {
    await api(`/forms/${formId}/settings`, 'PATCH', { spam: { challenge } });
    mark();
    onSaved();
  });
  const captchaReady = captcha.state === 'ready' && captcha.data.provider !== '' && captcha.data.secret_set;
  const options: Array<[typeof challenge, string, string]> = [
    ['none', 'Quiet checks only', 'A hidden field bots fill in, a check on how fast it was sent, and a limit per connection. Nobody notices them.'],
    ['proof_of_work', 'Add an invisible puzzle', "The visitor's browser solves a small puzzle when they press send. Needs JavaScript; no third parties."],
    ['captcha', 'Add a captcha', captchaReady ? `${captcha.state === 'ready' && captcha.data.provider === 'hcaptcha' ? 'hCaptcha' : 'Cloudflare Turnstile'}, as set up in Settings. Loads a script from that company.` : 'Set up Cloudflare Turnstile or hCaptcha in Settings first.'],
  ];
  return (
    <form class="card form-card" onSubmit={onSubmit}>
      <h2>Spam</h2>
      {error && <Notice tone="error">{error}</Notice>}
      {saved && <Notice tone="success">Saved.</Notice>}
      <p class="hint">Spam isn't refused: it goes to the Spam folder in Answers, sends no emails, and is deleted after 30 days.</p>
      <div class="presets">
        {options.map(([value, label, note]) => (
          <button key={value} type="button" class={`preset${challenge === value ? ' is-active' : ''}`} aria-pressed={challenge === value}
                  disabled={value === 'captcha' && !captchaReady} onClick={() => setChallenge(value)}>
            <strong>{label}</strong>
            <small>{note}</small>
          </button>
        ))}
      </div>
      <div class="actions"><Button type="submit" variant="primary" busy={busy}>Save</Button></div>
    </form>
  );
}

function RetentionCard({ formId, settings, onSaved }: { formId: string; settings: FormSettings; onSaved: () => void }) {
  const [keep, setKeep] = useState(settings.privacy.retention_days === null ? 'forever' : 'days');
  const [days, setDays] = useState(String(settings.privacy.retention_days ?? 365));
  const { saved, mark } = useSaved();
  const { busy, error, onSubmit } = useSubmit(async () => {
    const retention_days = keep === 'forever' ? null : Math.max(1, Math.round(Number(days) || 365));
    await api(`/forms/${formId}/settings`, 'PATCH', { privacy: { retention_days } });
    mark();
    onSaved();
  });
  return (
    <form class="card form-card" onSubmit={onSubmit}>
      <h2>Keeping answers</h2>
      {error && <Notice tone="error">{error}</Notice>}
      {saved && <Notice tone="success">Saved.</Notice>}
      <p class="hint">Privacy laws expect you to keep personal details only as long as you need them.</p>
      <label class="check"><input type="radio" name="keep" checked={keep === 'forever'} onChange={() => setKeep('forever')} /><span>Keep until I delete them</span></label>
      <label class="check"><input type="radio" name="keep" checked={keep === 'days'} onChange={() => setKeep('days')} />
        <span>Delete answers automatically after{' '}
          <input class="inline-number" type="number" min={1} max={36500} value={days} disabled={keep !== 'days'}
                 onInput={(e) => setDays(e.currentTarget.value)} aria-label="Days" /> days</span>
      </label>
      <div class="actions"><Button type="submit" variant="primary" busy={busy}>Save</Button></div>
    </form>
  );
}

/** "2026-12-01T17:00" in this browser's time, for a datetime-local box, from an ISO time. */
function toLocalInput(iso: string | null): string {
  if (!iso) return '';
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function LimitsCard({ formId, settings, onSaved }: { formId: string; settings: FormSettings; onSaved: () => void }) {
  const l = settings.limits;
  const [closeAt, setCloseAt] = useState(toLocalInput(l.close_at));
  const [max, setMax] = useState(l.max_submissions === null ? '' : String(l.max_submissions));
  const [message, setMessage] = useState(l.closed_message);
  const { saved, mark } = useSaved();
  const { busy, error, onSubmit } = useSubmit(async () => {
    await api(`/forms/${formId}/settings`, 'PATCH', {
      limits: {
        close_at: closeAt ? new Date(closeAt).toISOString() : null,
        max_submissions: max.trim() ? Math.max(1, Math.round(Number(max))) : null,
        closed_message: message,
      },
    });
    mark();
    onSaved();
  });
  return (
    <form class="card form-card" onSubmit={onSubmit}>
      <h2>Close automatically</h2>
      {error && <Notice tone="error">{error}</Notice>}
      {saved && <Notice tone="success">Saved.</Notice>}
      <p class="hint">For bookings, events and offers. The form closes at whichever comes first; leave both empty to keep it open.</p>
      <div class="form-grid">
        <label class="field">
          <span>Close on</span>
          <input type="datetime-local" value={closeAt} onInput={(e) => setCloseAt(e.currentTarget.value)} />
          <small class="muted">In this computer's time zone.</small>
        </label>
        <Field label="Or after this many answers" type="number" value={max} onValue={setMax} hint="Spam doesn't count." />
      </div>
      <TextArea label="Message once it's closed" value={message} onValue={setMessage} rows={2}
                hint="Leave empty for “This form isn't taking answers at the moment.”" />
      <div class="actions"><Button type="submit" variant="primary" busy={busy}>Save</Button></div>
    </form>
  );
}
