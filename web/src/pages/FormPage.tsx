/** One form's screens other than the builder: its bar, then the screen. */

import type { JSX } from 'preact';
import { api, type Form } from '../api';
import { FormBar, type FormTab } from '../builder/FormBuilder';
import { Link } from '../router';
import { sidesChanged } from '../sides';
import { Notice, useLoad } from '../ui';
import { FormSettingsPage } from './FormSettings';
import { FormShare } from './FormShare';
import { NotFound } from './NotFound';
import { Screen } from './Shell';
import { Figures } from './Stats';
import { Inbox } from './Submissions';

const SECTIONS: Record<string, (form: Form, path: string, reload: () => void) => JSX.Element> = {
  submissions: (form) => <Inbox form={form} />,
  figures: (form) => <Figures form={form} />,
  settings: (form, path) => <FormSettingsPage form={form} path={path} />,
  share: (form, path, reload) => <FormShare form={form} path={path} reload={reload} />,
};

export function FormScreen({ formId, section, path }: { formId: string; section: string; path: string }) {
  const [form, reload] = useLoad(() => api<Form>(`/forms/${formId}`), [formId]);
  const show = SECTIONS[section];
  return (
    <Screen path={path} bar={form.state === 'ready' && <FormBar form={form.data} active={section as FormTab} />}>
      {form.state === 'loading' && <p class="muted">Loading…</p>}
      {form.state === 'error' && (
        <>
          <Notice tone="error">{form.error}</Notice>
          <p style={{ marginTop: '12px' }}><Link href="/forms">← Back to forms</Link></p>
        </>
      )}
      {form.state === 'ready' && (show ? show(form.data, path, () => { reload(); sidesChanged(); }) : <NotFound />)}
    </Screen>
  );
}
