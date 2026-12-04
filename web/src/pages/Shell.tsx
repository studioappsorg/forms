/** The signed-in layout: the app bar across the top, the current screen below. */

import type { JSX } from 'preact';
import { useEffect } from 'preact/hooks';
import { match, navigate, usePath } from '../router';
import { AppBar } from '../nav';
import { FormBuilder } from '../builder/FormBuilder';
import { Account } from './Account';
import { FormShare } from './FormShare';
import { Submissions } from './Submissions';
import { FormSettingsPage } from './FormSettings';
import { Forms } from './Forms';
import { GettingStarted } from './GettingStarted';
import { NotFound } from './NotFound';
import { SettingsPage } from './Settings';
import { Users } from './Users';

type Params = Record<string, string>;

/** Exact patterns, most specific first. */
const ROUTES: Array<[string, (p: Params) => JSX.Element]> = [
  ['/forms', () => <Forms />],
  ['/settings', () => <SettingsPage />],
  ['/users', () => <Users />],
  ['/account', () => <Account />],
  ['/setup', () => <GettingStarted />],
];

const FORM_ROUTES: Array<[string, (p: Params) => JSX.Element]> = [
  ['/forms/:id', (p) => <FormBuilder key={p.id} formId={p.id!} />],
  ['/forms/:id/submissions', (p) => <Submissions key={p.id} formId={p.id!} />],
  ['/forms/:id/settings', (p) => <FormSettingsPage key={p.id} formId={p.id!} />],
  ['/forms/:id/share', (p) => <FormShare key={p.id} formId={p.id!} />],
];

export function Shell() {
  const rawPath = usePath();

  // The home address shows forms; fix the address bar once listeners are in place.
  useEffect(() => {
    if (rawPath === '/') navigate('/forms', { replace: true });
  }, [rawPath]);
  const path = rawPath === '/' ? '/forms' : rawPath;

  // One form's screens have their own layout: the app bar, then the form's bar.
  for (const [pattern, render] of FORM_ROUTES) {
    const params = match(pattern, path);
    if (params) return render(params);
  }

  let page: JSX.Element | null = null;
  for (const [pattern, render] of ROUTES) {
    const params = match(pattern, path);
    if (params) {
      page = render(params);
      break;
    }
  }

  return (
    <div class="shell">
      <AppBar />
      <main class="content">{page ?? <NotFound />}</main>
    </div>
  );
}
