/** Getting started: the few things to do before a form is taking answers. */

import { api, type SetupStatus } from '../api';
import { BASE, HUB, Link } from '../router';
import { Loading, PageHeader, useLoad } from '../ui';

const STEPS: Record<string, { title: string; text: string; link: (s: SetupStatus) => [string, string] }> = {
  business: {
    title: 'Name your business',
    text: 'Shown on your form pages and in the emails Forms sends.',
    link: () => ['/settings', 'Go to Settings'],
  },
  sending: {
    title: 'Connect an email service',
    text: 'So you hear about every new answer, and people can get a reply.',
    link: () => ['/settings/email', 'Set up email'],
  },
  form: {
    title: 'Make a form',
    text: 'Start from a template (contact, enquiry, quote request, RSVP, feedback) and change it to suit.',
    link: (s) => (s.first_form ? [`/forms/${s.first_form.id}`, 'Open it'] : ['/forms', 'Go to Forms']),
  },
  publish: {
    title: 'Publish it',
    text: 'In the builder, choose Publish. Then share the link or put it on your website from Share.',
    link: (s) => (s.first_form ? [`/forms/${s.first_form.id}`, 'Open the builder'] : ['/forms', 'Go to Forms']),
  },
  answer: {
    title: 'Send it once yourself',
    text: 'Fill it in as a visitor would, and check the answer arrives in Answers and the email in your inbox.',
    link: (s) => (s.published_form ? [`/f/${s.published_form.slug}`, 'Open the form'] : ['/forms', 'Go to Forms']),
  },
};

export function GettingStarted() {
  const [status] = useLoad(() => api<SetupStatus>('/setup'));
  return (
    <>
      <PageHeader title="Getting started" intro="A few steps to your first answer. Each one ticks itself off when it's done." />
      <Loading result={status}>
        {() => status.state === 'ready' && (() => {
          const s = status.data;
          const done = s.steps.filter((step) => step.done).length;
          return (
            <>
              <div class="setup-progress"><div class="setup-progress__bar" style={{ width: `${(done / s.steps.length) * 100}%` }} /></div>
              <p class="setup-count muted">{done} of {s.steps.length} done{s.complete ? ". You're all set." : ''}</p>
              <ol class="steps">
                {s.steps.map((step, i) => {
                  const info = STEPS[step.key]!;
                  const [href, label] = info.link(s);
                  const external = href.startsWith('/f/');
                  return (
                    <li key={step.key} class={`step${step.done ? ' is-done' : ' is-open'}`}>
                      <div class="step__head">
                        <span class="step__mark" aria-hidden="true">{step.done ? '✓' : i + 1}</span>
                        <span>
                          <strong>{info.title}</strong>{step.done && <span class="muted"> · done</span>}
                          <small>{info.text}</small>
                        </span>
                        <span class="step__action">
                          {external
                            ? <a class="btn btn--plain" href={BASE + href} target="_blank" rel="noopener">{label} ↗</a>
                            : <Link class="btn btn--plain" href={href}>{label}</Link>}
                        </span>
                      </div>
                    </li>
                  );
                })}
              </ol>
              <p class="hint setup-extra">
                  When you're ready: connect Campaign and Ledger in <Link href="/settings/apps">Settings, Studio Apps</Link>
                  {s.studio_apps ? ' (done)' : ''}, {HUB ? 'add people in StudioHub' : <>add your team in <Link href="/users">Users</Link></>}, and choose
                  how long to keep answers in each form's settings.
              </p>
            </>
          );
        })()}
      </Loading>
    </>
  );
}
