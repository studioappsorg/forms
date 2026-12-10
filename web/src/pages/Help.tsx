/** Help: short answers to the common questions, one click from anywhere. */

import type { ComponentChildren } from 'preact';
import { HUB, Link } from '../router';
import { PageHeader } from '../ui';

const QUESTIONS: Array<[string, ComponentChildren]> = [
  ['How do people fill in my form?', <>Press Publish in the builder, then choose Share. Send the link in an email, a text or a post, or choose Your website to put the form on a page there.</>],
  ['I changed my form. Do people see it?', <>Not until you press Publish again. Forms keeps a copy of each version, under Share.</>],
  ['How do I hear about new answers?', <>In the form’s Settings, tick Email every new answer and put in your address. When the email comes, press Reply to answer the person.</>],
  ['Where do I read the answers?', <>In <Link href="/forms">Forms</Link>, click a form’s number of answers. Press Download there for a spreadsheet.</>],
  ['How do I stop taking answers?', <>Under Share, press Close the form. Or in Settings, choose a closing day or a number of answers.</>],
  ['I’m getting spam. What can I do?', <>In the form’s Settings, choose Spam. Quiet checks are enough for most forms; if rubbish still gets through, turn on the invisible puzzle.</>],
  ['Can answers go to Campaign or Ledger?', <>Yes. In the form’s Settings, choose Pass answers on. People only join a mailing list if they tick the box.</>],
  ['Someone asked what I hold about them.', <>In <Link href="/settings/privacy">Settings, Privacy requests</Link>, find their email, then download a copy for them or delete it all.</>],
  ['Where is my data?', HUB
    ? <>On your server. StudioHub backs it up with everything else.</>
    : <>In one file on your server, backed up daily by the installer. Two weeks of backups are kept.</>],
];

export function Help() {
  return (
    <>
      <PageHeader title="Help" intro="Quick answers. Click a question." />
      <div class="help">
        {QUESTIONS.map(([q, a]) => (
          <details class="card" key={q} name="help">
            <summary><strong>{q}</strong></summary>
            <p class="help-answer">{a}</p>
          </details>
        ))}
        <p class="muted small">Getting started again: <Link href="/setup">the first steps</Link>.</p>
      </div>
    </>
  );
}
