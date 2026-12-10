/**
 * Getting started: the few things to do before a form is taking answers, each done right here.
 * Steps tick themselves off; any can be opened again, and nothing changes until a button is
 * pressed, so running them again is safe.
 */

import { useEffect, useState } from 'preact/hooks';
import { api, type Form, type FormTemplate, type Settings, type SetupStatus } from '../api';
import { BASE, HUB, Link } from '../router';
import { Button, CopyText, Field, Loading, Notice, PageHeader, useLoad, useSubmit } from '../ui';
import { SendingCard } from './SendingCard';

const TITLES: Record<string, [title: string, why: string]> = {
  business: ['Name your business', 'Shown on your form pages and in the emails Forms sends.'],
  sending: ['Connect an email service', 'So you hear about every new answer, and people can get a reply.'],
  form: ['Make a form', 'Start from a template and change it to suit.'],
  publish: ['Publish it, and share its link', 'People can fill it in once it’s published.'],
  answer: ['Send it once yourself', 'Fill it in as a visitor would, and check the answer arrives.'],
};

export function GettingStarted() {
  const [data, reload] = useLoad(() => Promise.all([api<SetupStatus>('/setup'), api<Settings>('/settings')]));
  const [open, setOpen] = useState<string | null>(null);
  const status = data.state === 'ready' ? data.data[0] : null;
  // Open the first unfinished step when the status arrives, and the next one after each step.
  useEffect(() => {
    if (status) setOpen(status.steps.find((s) => !s.done)?.key ?? null);
  }, [status]);
  return (
    <>
      <PageHeader title="Getting started" intro="A few steps to your first answer. Each one ticks itself off when it's done." />
      <Loading result={data}>
        {() => {
          if (data.state !== 'ready') return null;
          const [setup, settings] = data.data;
          const done = setup.steps.filter((step) => step.done).length;
          return (
            <>
              <div class="setup-progress"><div class="setup-progress__bar" style={{ width: `${(done / setup.steps.length) * 100}%` }} /></div>
              <p class="setup-count muted">{done} of {setup.steps.length} done{setup.complete ? ". You're all set." : ''}</p>
              <ol class="rail">
                {setup.steps.map((step, i) => (
                  <li key={step.key} class={`rail__step${open === step.key ? ' is-open' : ''}${step.done ? ' is-done' : ''}`}>
                    <button type="button" onClick={() => setOpen(step.key)} aria-current={open === step.key ? 'step' : undefined}>
                      <span class="step__mark" aria-hidden="true">{step.done ? '✓' : i + 1}</span>
                      <span>{(TITLES[step.key] ?? [step.key])[0]}</span>
                    </button>
                  </li>
                ))}
              </ol>
              {open && (
                <section class="card rail__body">
                  <h2>{(TITLES[open] ?? [open])[0]}{setup.steps.find((x) => x.key === open)?.done && <span class="muted small"> · done</span>}</h2>
                  <p class="hint">{(TITLES[open] ?? ['', ''])[1]}</p>
                  <StepBody step={open} setup={setup} settings={settings} onChange={reload} />
                </section>
              )}
              {setup.complete && <Notice tone="success">All set. <Link href="/forms">Go to your forms →</Link></Notice>}
              <p class="hint setup-extra">
                When you're ready: connect Campaign and Ledger in <Link href="/settings/apps">Settings, Studio Apps</Link>
                {setup.studio_apps ? ' (done)' : ''}, {HUB ? 'add people in StudioHub' : <>add your team in <Link href="/users">Users</Link></>}, and choose
                how long to keep answers in each form's settings.
              </p>
            </>
          );
        }}
      </Loading>
    </>
  );
}

function StepBody({ step, setup, settings, onChange }: { step: string; setup: SetupStatus; settings: Settings; onChange: () => void }) {
  switch (step) {
    case 'business': return <Business settings={settings} onDone={onChange} />;
    case 'sending': return <SendingCard settings={settings} onSaved={onChange} />;
    case 'form': return <FirstForm setup={setup} onDone={onChange} />;
    case 'publish': return <Publish setup={setup} onDone={onChange} />;
    case 'answer': return <TryIt setup={setup} onCheck={onChange} />;
    default: return null;
  }
}

function Business({ settings, onDone }: { settings: Settings; onDone: () => void }) {
  const [name, setName] = useState(settings.business.name);
  const { busy, error, onSubmit } = useSubmit(async () => {
    await api('/settings/business', 'PATCH', { name, time_zone: settings.business.time_zone });
    onDone();
  });
  return (
    <form class="form" onSubmit={onSubmit}>
      {error && <Notice tone="error">{error}</Notice>}
      <Field label="Business name" value={name} onValue={setName} required />
      <div class="actions"><Button type="submit" variant="primary" busy={busy}>Save</Button></div>
    </form>
  );
}

function FirstForm({ setup, onDone }: { setup: SetupStatus; onDone: () => void }) {
  const [name, setName] = useState('');
  const [starter, setStarter] = useState('contact');
  const [templates] = useLoad(() => api<{ data: FormTemplate[] }>('/templates'));
  const { busy, error, onSubmit } = useSubmit(async () => {
    await api<Form>('/forms', 'POST', { name, starter });
    onDone();
  });
  return (
    <form class="form" onSubmit={onSubmit}>
      {error && <Notice tone="error">{error}</Notice>}
      {setup.first_form && <p class="muted">You've made one already. <Link href={`/forms/${setup.first_form.id}`}>Open it</Link>, or make another here.</p>}
      <Field label="Name" value={name} onValue={setName} placeholder="e.g. Website enquiry" required hint="Only you see this." />
      <div class="presets presets--grid">
        {templates.state === 'ready' && templates.data.data.map((t) => (
          <button key={t.id} type="button" class={`preset${starter === t.id ? ' is-active' : ''}`} onClick={() => setStarter(t.id)} aria-pressed={starter === t.id}>
            <strong>{t.name}</strong>
            <small>{t.description}</small>
          </button>
        ))}
      </div>
      <div class="actions"><Button type="submit" variant="primary" busy={busy}>Make it</Button></div>
    </form>
  );
}

function Publish({ setup, onDone }: { setup: SetupStatus; onDone: () => void }) {
  const which = setup.published_form ?? setup.first_form;
  const [form, reload] = useLoad(() => (which ? api<Form>(`/forms/${which.id}`) : Promise.resolve(null)), [which?.id]);
  const { busy, error, onSubmit } = useSubmit(async () => {
    if (!which) return;
    await api<Form>(`/forms/${which.id}/publish`, 'POST');
    reload();
    onDone();
  });
  if (!which) return <p class="muted">Make a form first.</p>;
  if (form.state !== 'ready' || !form.data) return null;
  const f = form.data;
  return (
    <form class="form" onSubmit={onSubmit}>
      {error && <Notice tone="error">{error}</Notice>}
      {f.published_version === null
        ? <p>{f.name} isn't published yet. Look it over in the builder first if you like: <Link href={`/forms/${f.id}`}>open it</Link>.</p>
        : <p>{f.name} is published. Send this link in an email, a text or a post:</p>}
      {f.published_version !== null && <CopyText text={f.url} />}
      <div class="actions">
        {f.published_version === null && <Button type="submit" variant="primary" busy={busy}>Publish it</Button>}
        {f.published_version !== null && <Link class="btn" href={`/forms/${f.id}/share/website`}>Put it on your website</Link>}
      </div>
    </form>
  );
}

function TryIt({ setup, onCheck }: { setup: SetupStatus; onCheck: () => void }) {
  if (!setup.published_form) return <p class="muted">Publish a form first.</p>;
  return (
    <div class="form">
      <p>Open your form, fill it in and send it. Then press Check: this ticks itself off when your answer has arrived.</p>
      <div class="actions">
        <a class="btn btn--primary" href={`${BASE}/f/${setup.published_form.slug}`} target="_blank" rel="noopener">Open the form ↗</a>
        <Button onClick={onCheck}>Check</Button>
      </div>
    </div>
  );
}
