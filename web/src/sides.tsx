/**
 * The panels beside every screen. Left: what to do next, and how it's going. Right: how to do
 * what this screen is for, in a few short steps, with the exact words on the buttons.
 */

import type { PanelContent } from '@studioapps/ui';
import { useEffect, useState } from 'preact/hooks';
import { api, type FormSummary, type SetupStatus } from './api';
import { HUB, Link } from './router';
import { count } from './ui';

// ---------------------------------------------------------------------------
// Left: what to do next

const changes = new EventTarget();
/** Something was read, published or set up: the left panel reads itself again. */
export function sidesChanged(): void {
  changes.dispatchEvent(new Event('change'));
}

interface Overview { forms: FormSummary[]; setup: SetupStatus }

export function useNextSteps(path: string): PanelContent {
  const [overview, setOverview] = useState<Overview | null>(null);
  useEffect(() => {
    let current = true;
    const load = () => {
      Promise.all([api<{ data: FormSummary[] }>('/forms?limit=200'), api<SetupStatus>('/setup')])
        .then(([forms, setup]) => current && setOverview({ forms: forms.data, setup }))
        .catch(() => undefined);
    };
    load();
    changes.addEventListener('change', load);
    return () => {
      current = false;
      changes.removeEventListener('change', load);
    };
  }, [path]);
  return {
    title: 'What to do next',
    count: overview ? overview.forms.filter((f) => f.new_submissions).length : 0,
    body: overview && <NextSteps overview={overview} />,
  };
}

const SETUP_WORDS: Record<string, string> = {
  business: 'Name your business', sending: 'Set up email', form: 'Make your first form',
  publish: 'Publish a form', answer: 'Try your form yourself',
};

function NextSteps({ overview: { forms, setup } }: { overview: Overview }) {
  const items: Array<{ href: string; title: string; detail: string; now?: boolean }> = [];
  for (const f of forms.filter((x) => x.new_submissions)) {
    items.push({ href: `/forms/${f.id}/submissions`, title: count(f.new_submissions!, 'new answer'), detail: f.name, now: true });
  }
  const step = setup.steps.find((s) => !s.done);
  if (step) {
    const done = setup.steps.filter((s) => s.done).length;
    items.push({ href: '/setup', title: SETUP_WORDS[step.key] ?? 'Finish setting up', detail: `Getting started: ${done} of ${setup.steps.length} done` });
  }
  for (const f of forms) {
    if (f.published_version === null) items.push({ href: `/forms/${f.id}`, title: `Publish “${f.name}”`, detail: 'Nobody can see it yet' });
    else if (f.unpublished_changes) items.push({ href: `/forms/${f.id}`, title: `Publish “${f.name}” again`, detail: 'People see it without your changes' });
  }
  const shown = items.slice(0, 6);
  return (
    <>
      <ul class="next-list">
        {shown.map((i) => (
          <li key={i.href + i.title} class={`next${i.now ? ' next--now' : ''}`}>
            <Link href={i.href} class="next__link"><strong>{i.title}</strong><span>{i.detail}</span></Link>
          </li>
        ))}
        {!items.length && <li class="muted">Nothing waiting. You’re up to date.</li>}
      </ul>
      <h3 class="side-title">How it’s going</h3>
      <dl class="side-figures">
        <div><dt>Forms taking answers</dt><dd>{forms.filter((f) => f.status === 'open').length}</dd></div>
        <div><dt>Answers so far</dt><dd>{forms.reduce((n, f) => n + (f.submissions ?? 0), 0).toLocaleString()}</dd></div>
        <div><dt>Not read yet</dt><dd>{forms.reduce((n, f) => n + (f.new_submissions ?? 0), 0).toLocaleString()}</dd></div>
      </dl>
    </>
  );
}

// ---------------------------------------------------------------------------
// Right: how to

interface Help { steps?: string[]; good?: string[] }

/** Most specific first: the first that matches is used. */
const HELP: Array<[screen: RegExp, help: Help]> = [
  [/^\/forms\/[^/]+\/submissions/, {
    steps: ['Click a name to read what they sent.', 'Press Notes to jot down what you did.', 'When it’s dealt with, change Read to Done.'],
    good: ['Click the star to find one again.', 'Download gives you a file that opens in Excel.', 'Wrongly in Spam? Press Not spam.'],
  }],
  [/^\/forms\/[^/]+\/figures/, {
    good: ['A view is someone opening the form.', 'Lots of views but few answers? Try asking fewer questions.'],
  }],
  [/^\/forms\/[^/]+\/settings\/reply/, {
    steps: ['Tick Send an automatic reply.', 'Write your message.', 'Press Save.'],
    good: ['Click Their name to put it in your message. Each person sees their own.'],
  }],
  [/^\/forms\/[^/]+\/settings\/pass-on/, {
    good: ['Most forms don’t need this.', 'Campaign adds people to a mailing list. Ledger makes a job to do.', 'People only join a list if they tick the box.'],
  }],
  [/^\/forms\/[^/]+\/settings\/closing/, {
    steps: ['Choose a day, or a number of answers.', 'Press Save.'],
    good: ['Good for events and offers.', 'Leave both empty to keep the form open.'],
  }],
  [/^\/forms\/[^/]+\/settings\/spam/, {
    good: ['Quiet checks are enough for most forms.', 'Still getting rubbish? Try the invisible puzzle.'],
  }],
  [/^\/forms\/[^/]+\/settings\/keeping/, {
    good: ['Keep people’s details only as long as you need them.'],
  }],
  [/^\/forms\/[^/]+\/settings\/copy/, {
    good: ['Copying is a quick way to start a similar form.', 'Deleting a form deletes its answers too.'],
  }],
  [/^\/forms\/[^/]+\/settings/, {
    steps: ['Tick Email every new answer.', 'Put in your email address.', 'Press Save.'],
    good: ['When the email comes, press Reply to answer the person.'],
  }],
  [/^\/forms\/[^/]+\/share\/website/, {
    steps: ['Press Copy.', 'In your website, add a Custom HTML block where the form should go.', 'Paste, and save the page.'],
    good: ['Someone else looks after your website? Email them the code.'],
  }],
  [/^\/forms\/[^/]+\/share\/address/, {
    good: ['Only change this before you share the link. Old links stop working.'],
  }],
  [/^\/forms\/[^/]+\/share\/versions/, {
    good: ['Each time you press Publish, Forms keeps a copy here.'],
  }],
  [/^\/forms\/[^/]+\/share/, {
    steps: ['Press Copy.', 'Paste the link in an email, a text or a post.'],
    good: ['Want it on your own website? Choose Your website.', 'Had enough answers? Press Close the form.'],
  }],
  [/^\/forms/, {
    steps: ['Press New form and pick one to start from.', 'Click any question to change it.', 'Press Publish, then share the link.'],
    good: ['Click a form’s name to change it.', 'Click its answers to read them.'],
  }],
  [/^\/settings\/email/, {
    steps: ['Say who emails come from.', 'Choose your email service and fill it in.', 'Send yourself a test.'],
    good: ['You only do this once.', 'If someone looks after your email, they can help with this page.'],
  }],
  [/^\/settings\/apps/, {
    steps: ['In the other app, make an API key.', 'Paste it here with the app’s address.', 'Press Save and check.'],
    good: ['Only needed if you use Campaign or Ledger.'],
  }],
  [/^\/settings\/privacy/, {
    steps: ['Put in their email address.', 'Press Find.', 'Download a copy for them, or delete it all.'],
    good: ['For when someone asks what you know about them.'],
  }],
  [/^\/settings\/(captcha|keys)/, { good: ['Most people never need this page.'] }],
  [/^\/settings/, {
    steps: ['Put in your business name.', 'Press Save.'],
    good: ['It shows on your forms and in emails.'],
  }],
  [/^\/users/, {
    steps: ['Press Add a person.', 'Put in their name, email and a first password.', 'Tell them the password.'],
    good: ['A Member can do everything except add people and make keys.'],
  }],
  [/^\/account/, { good: ['A few words in a row make a good password.'] }],
  [/^\/help/, { good: ['Click a question to see its answer.'] }],
  [/^\/setup/, { good: ['Do these in order. Each takes a few minutes.', 'You can stop and come back any time.'] }],
];

if (HUB) HELP.unshift([/^\/settings\/?(business)?$/, { steps: ['Put in your business name.', 'Press Save.'], good: ['Email and people are set up in StudioHub.'] }]);

export function HowToList({ steps, good }: Help) {
  return (
    <div class="howto">
      {steps && <ol class="howto__steps">{steps.map((s) => <li key={s}>{s}</li>)}</ol>}
      {steps && good && <h3 class="side-title">Good to know</h3>}
      {good && <ul class="howto__good">{good.map((g) => <li key={g}>{g}</li>)}</ul>}
    </div>
  );
}

export function helpFor(path: string): PanelContent | undefined {
  const help = HELP.find(([screen]) => screen.test(path))?.[1];
  return help && {
    title: 'How to',
    body: (
      <>
        <HowToList {...help} />
        {path !== '/help' && <p class="howto__more"><Link href="/help">More answers</Link></p>}
      </>
    ),
  };
}
