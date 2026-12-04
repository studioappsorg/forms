/** The layout for one form's screens other than the builder: its bar, then the screen. */

import type { ComponentChildren } from 'preact';
import { api, type Form } from '../api';
import { FormBar, type FormTab } from '../builder/FormBuilder';
import { AppBar } from '../nav';
import { Link } from '../router';
import { Notice, useLoad } from '../ui';

export function FormPage({ formId, tab, wide, children }: {
  formId: string;
  tab: FormTab;
  wide?: boolean;
  children: (form: Form, reload: () => void, setForm: (form: Form) => void) => ComponentChildren;
}) {
  const [form, reload] = useLoad(() => api<Form>(`/forms/${formId}`), [formId]);
  return (
    <div class="shell">
      <AppBar />
      {form.state === 'ready' && <FormBar form={form.data} active={tab} />}
      <main class={`content${wide ? ' content--wide' : ''}`}>
        {form.state === 'loading' && <p class="muted">Loading…</p>}
        {form.state === 'error' && (
          <>
            <Notice tone="error">{form.error}</Notice>
            <p style={{ marginTop: '12px' }}><Link href="/forms">← Back to forms</Link></p>
          </>
        )}
        {form.state === 'ready' && children(form.data, reload, () => reload())}
      </main>
    </div>
  );
}
