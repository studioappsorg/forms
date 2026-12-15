/** A form's settings → Pass answers on: to Campaign, Ledger and webhooks. */

import { useEffect, useState } from 'preact/hooks';
import { api, type Form, type FormSettings, type Settings } from '../api';
import { Link } from '../router';
import { Button, Checkbox, CopyText, describe, Field, Notice, Select, useLoad, useSubmit } from '../ui';

interface MailList { id: string; name: string; double_opt_in: boolean }

export function RoutingCard({ form, settings, onSaved }: { form: Form; settings: FormSettings; onSaved: () => void }) {
  const r = settings.routing;
  const [install] = useLoad(() => api<Settings>('/settings'));
  const [mail, setMail] = useState(r.campaign);
  const [ledger, setLedger] = useState(r.ledger);
  const [lists, setLists] = useState<MailList[] | null>(null);
  const [listError, setListError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [part, setPart] = useState<'campaign' | 'ledger' | 'webhooks'>('campaign');
  const consentFields = form.definition.fields.filter((f) => f.type === 'consent');
  const hasEmail = form.definition.fields.some((f) => f.contact === 'email');
  const mailConnected = install.state === 'ready' && install.data.campaign.api_key_set && Boolean(install.data.campaign.url);
  const ledgerConnected = install.state === 'ready' && install.data.ledger.api_key_set && Boolean(install.data.ledger.url);

  useEffect(() => {
    if (!mail.enabled || !mailConnected || lists) return;
    api<{ data: MailList[] }>('/integrations/campaign/lists')
      .then((l) => setLists(l.data))
      .catch((e: unknown) => setListError(describe(e)));
  }, [mail.enabled, mailConnected]);

  const { busy, error, onSubmit } = useSubmit(async () => {
    await api(`/forms/${form.id}/settings`, 'PATCH', { routing: { campaign: mail, ledger: ledger } });
    setSaved(true);
    setTimeout(() => setSaved(false), 2500);
    onSaved();
  });

  return (
    <form class="card form-card" onSubmit={onSubmit}>
      <h2>Pass answers on</h2>
      <div class="segmented" role="group" aria-label="Where to">
        {([['campaign', 'Campaign'], ['ledger', 'Ledger'], ['webhooks', 'Anything else']] as const).map(([key, name]) => (
          <button key={key} type="button" class={part === key ? 'is-active' : ''} aria-pressed={part === key} onClick={() => setPart(key)}>{name}</button>
        ))}
      </div>
      {error && <Notice tone="error">{error}</Notice>}
      {saved && <Notice tone="success">Saved.</Notice>}
      {install.state === 'ready' && ((part === 'campaign' && !mailConnected) || (part === 'ledger' && !ledgerConnected)) && (
        <p class="hint">To use this, first connect {part === 'campaign' ? 'Campaign' : 'Ledger'} in <Link href="/settings/apps">Settings, Studio Apps</Link>.</p>
      )}

      <div class="inset" hidden={part !== 'campaign'}>
        {mail.covered_by && (
          <Notice tone={mail.enabled ? 'error' : 'info'}>
            {mail.enabled
              ? `The StudioHub automation “${mail.covered_by}” also adds this form's answers to a list. With both on, people are added twice.`
              : `The StudioHub automation “${mail.covered_by}” does this now, so this is switched off.`}
          </Notice>
        )}
        <Checkbox label="Add people to a Campaign list" checked={mail.enabled} disabled={!mailConnected}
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
              <Notice tone="error">Add a Tick to agree question (e.g. “Send me the occasional newsletter”) to the form first.</Notice>
            )}
            {!hasEmail && <Notice tone="error">Mark an Email field as the contact's email address in the builder.</Notice>}
            {lists?.find((l) => l.id === mail.list_id)?.double_opt_in && (
              <p class="hint">This list uses double opt-in in Campaign. People added from Forms are subscribed straight away, with the tick recorded as their consent.</p>
            )}
          </>
        )}
      </div>

      <div class="inset" hidden={part !== 'ledger'}>
        <Checkbox label="Create a task in Ledger" checked={ledger.enabled} disabled={!ledgerConnected}
                  onChecked={(enabled) => setLedger({ ...ledger, enabled })}
                  hint="With their details and answers, and a link back to the answer." />
        {ledger.enabled && (
          <Field label="Task" value={ledger.title} onValue={(title) => setLedger({ ...ledger, title })}
                 hint="{{name}} is their name; any field's key works too, like {{service}}." />
        )}
      </div>
      {part !== 'webhooks' && <div class="actions"><Button type="submit" variant="primary" busy={busy}>Save</Button></div>}
      {part === 'webhooks' && <Webhooks formId={form.id} hooks={r.webhooks} onChanged={onSaved} />}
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
          <Field label="Add an address" type="url" value={url} onValue={setUrl} placeholder="https://example.com/forms" />
          <Button disabled={!url} onClick={() => void call(async () => { await api(`/forms/${formId}/webhooks`, 'POST', { url }); setUrl(''); })}>Add</Button>
        </div>
      )}
    </div>
  );
}
