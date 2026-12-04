/** A form's settings → Pass answers on: to MailStudio, LedgerStudio and webhooks. */

import { useEffect, useState } from 'preact/hooks';
import { api, type Form, type FormSettings, type Settings } from '../api';
import { Link } from '../router';
import { Button, Checkbox, CopyText, describe, Field, Notice, Select, useLoad, useSubmit } from '../ui';

interface MailList { id: string; name: string; double_opt_in: boolean }

export function RoutingCard({ form, settings, onSaved }: { form: Form; settings: FormSettings; onSaved: () => void }) {
  const r = settings.routing;
  const [install] = useLoad(() => api<Settings>('/settings'));
  const [mail, setMail] = useState(r.mailstudio);
  const [ledger, setLedger] = useState(r.ledgerstudio);
  const [lists, setLists] = useState<MailList[] | null>(null);
  const [listError, setListError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const consentFields = form.definition.fields.filter((f) => f.type === 'consent');
  const hasEmail = form.definition.fields.some((f) => f.contact === 'email');
  const mailConnected = install.state === 'ready' && install.data.mailstudio.api_key_set && Boolean(install.data.mailstudio.url);
  const ledgerConnected = install.state === 'ready' && install.data.ledgerstudio.api_key_set && Boolean(install.data.ledgerstudio.url);

  useEffect(() => {
    if (!mail.enabled || !mailConnected || lists) return;
    api<{ data: MailList[] }>('/integrations/mailstudio/lists')
      .then((l) => setLists(l.data))
      .catch((e: unknown) => setListError(describe(e)));
  }, [mail.enabled, mailConnected]);

  const { busy, error, onSubmit } = useSubmit(async () => {
    await api(`/forms/${form.id}/settings`, 'PATCH', { routing: { mailstudio: mail, ledgerstudio: ledger } });
    setSaved(true);
    setTimeout(() => setSaved(false), 2500);
    onSaved();
  });

  return (
    <form class="card form-card" onSubmit={onSubmit}>
      <h2>Pass answers on</h2>
      {error && <Notice tone="error">{error}</Notice>}
      {saved && <Notice tone="success">Saved.</Notice>}
      {install.state === 'ready' && !mailConnected && !ledgerConnected && (
        <p class="hint">Connect MailStudio or LedgerStudio in <Link href="/settings">Settings → Studio Apps</Link> to use them here.</p>
      )}

      <div class="inset">
        <Checkbox label="Add people to a MailStudio list" checked={mail.enabled} disabled={!mailConnected}
                  onChecked={(enabled) => setMail({ ...mail, enabled })}
                  hint="Only when they tick the consent box below, and only with an email address." />
        {mail.enabled && (
          <>
            {listError && <Notice tone="error">{listError}</Notice>}
            <Select label="List" value={mail.list_id}
                    onValue={(id) => setMail({ ...mail, list_id: id, list_name: lists?.find((l) => l.id === id)?.name ?? '' })}
                    options={[['', lists ? 'Choose a list…' : 'Loading…'], ...(lists ?? []).map((l): [string, string] => [l.id, l.name])]} />
            {consentFields.length ? (
              <Select label="When this is ticked" value={mail.consent_field}
                      onValue={(consent_field) => setMail({ ...mail, consent_field })}
                      options={[['', 'Choose…'], ...consentFields.map((f): [string, string] => [f.key, f.text || f.label || f.key])]} />
            ) : (
              <Notice tone="error">Add a Consent field (e.g. “Send me the occasional newsletter”) to the form first.</Notice>
            )}
            {!hasEmail && <Notice tone="error">Mark an Email field as the contact's email address in the builder.</Notice>}
            {lists?.find((l) => l.id === mail.list_id)?.double_opt_in && (
              <p class="hint">This list uses double opt-in in MailStudio. People added from FormStudio are subscribed straight away, with the tick recorded as their consent.</p>
            )}
          </>
        )}
      </div>

      <div class="inset">
        <Checkbox label="Create a task in LedgerStudio" checked={ledger.enabled} disabled={!ledgerConnected}
                  onChecked={(enabled) => setLedger({ ...ledger, enabled })}
                  hint="With their details and answers, and a link back to the answer." />
        {ledger.enabled && (
          <Field label="Task" value={ledger.title} onValue={(title) => setLedger({ ...ledger, title })}
                 hint="{{name}} is their name; any field's key works too, like {{service}}." />
        )}
      </div>
      <div class="actions"><Button type="submit" variant="primary" busy={busy}>Save</Button></div>

      <Webhooks formId={form.id} hooks={r.webhooks} onChanged={onSaved} />
    </form>
  );
}

function Webhooks({ formId, hooks, onChanged }: { formId: string; hooks: FormSettings['routing']['webhooks']; onChanged: () => void }) {
  const [url, setUrl] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [results, setResults] = useState<Record<number, { ok: boolean; message: string }>>({});
  const call = async (action: () => Promise<unknown>) => {
    setError(null);
    try {
      await action();
      onChanged();
    } catch (e) {
      setError(describe(e));
    }
  };
  return (
    <div class="inset">
      <div><strong>Webhooks</strong> <span class="muted small">For anything else: each answer is sent as JSON to these addresses, signed with their secret.</span></div>
      {error && <Notice tone="error">{error}</Notice>}
      {hooks.map((hook, i) => (
        <div key={hook.url + i} class="webhook">
          <code>{hook.url}</code>
          <div class="muted small">Secret: <CopyText text={hook.secret} /></div>
          <div class="row-actions">
            <Button onClick={() => void api<{ ok: boolean; message: string }>(`/forms/${formId}/webhooks/${i}/test`, 'POST')
              .then((r) => setResults({ ...results, [i]: r })).catch((e: unknown) => setError(describe(e)))}>Send a test</Button>
            <Button variant="danger" onClick={() => void call(() => api(`/forms/${formId}/webhooks/${i}`, 'DELETE'))}>Remove</Button>
          </div>
          {results[i] && <Notice tone={results[i]!.ok ? 'success' : 'error'}>{results[i]!.message}</Notice>}
        </div>
      ))}
      {hooks.length < 5 && (
        <div class="toolbar">
          <Field label="Add an address" type="url" value={url} onValue={setUrl} placeholder="https://example.com/formstudio" />
          <Button disabled={!url} onClick={() => void call(async () => { await api(`/forms/${formId}/webhooks`, 'POST', { url }); setUrl(''); })}>Add</Button>
        </div>
      )}
    </div>
  );
}
