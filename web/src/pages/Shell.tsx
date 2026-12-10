/** The signed-in layout: the app bar across the top, then the current screen with what to do
 * next on its left and how to do it on its right. */

import { openDrawer, Workspace } from '@studioapps/ui';
import type { ComponentChildren, JSX } from 'preact';
import { useEffect, useRef } from 'preact/hooks';
import { match, navigate, usePath } from '../router';
import { AppBar } from '../nav';
import { helpFor, useNextSteps } from '../sides';
import { FormBuilder } from '../builder/FormBuilder';
import { Account } from './Account';
import { FormScreen } from './FormPage';
import { Forms } from './Forms';
import { GettingStarted } from './GettingStarted';
import { Help } from './Help';
import { NotFound } from './NotFound';
import { SettingsPage } from './Settings';
import { Users } from './Users';

const ROUTES: Array<[string, () => JSX.Element]> = [
  ['/forms', () => <Forms />],
  ['/settings', () => <SettingsPage />],
  ['/settings/:tab', () => <SettingsPage />],
  ['/users', () => <Users />],
  ['/account', () => <Account />],
  ['/setup', () => <GettingStarted />],
  ['/help', () => <Help />],
];

export function Shell() {
  const rawPath = usePath();
  // A link in a side panel (More answers, say) closes it on the way.
  useEffect(() => openDrawer(null), [rawPath]);

  // The home address shows forms; fix the address bar once listeners are in place.
  useEffect(() => {
    if (rawPath === '/') navigate('/forms', { replace: true });
  }, [rawPath]);
  const path = rawPath === '/' ? '/forms' : rawPath;

  // The builder has the whole window.
  const building = match('/forms/:id', path);
  if (building) return <FormBuilder key={building.id} formId={building.id!} />;

  const form = match('/forms/:id/:section', path) ?? match('/forms/:id/:section/:tab', path);
  if (form) return <FormScreen key={form.id} formId={form.id!} section={form.section!} path={path} />;

  const page = ROUTES.find(([pattern]) => match(pattern, path))?.[1];
  return <Screen path={path}>{page ? page() : <NotFound />}</Screen>;
}

/** One screen. `bar` goes under the app bar: the open form's tabs. */
export function Screen({ path, bar, children }: { path: string; bar?: ComponentChildren; children: ComponentChildren }) {
  const left = useNextSteps(path);
  const main = useRef<HTMLElement>(null);
  // On a computer this part scrolls, not the window, so a new screen starts at its top.
  useEffect(() => main.current?.scrollTo(0, 0), [path]);
  return (
    <div class="shell shell--app">
      <AppBar />
      {bar}
      <Workspace left={left} right={helpFor(path)}>
        <main class="content" ref={main}><div class="content__page">{children}</div></main>
      </Workspace>
    </div>
  );
}
