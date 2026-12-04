/** People who can log in. Owners manage logins and API keys; members do everything else. */

import { useState } from 'preact/hooks';
import { api, type Role, type User } from '../api';
import { HUB } from '../router';
import { useSession } from '../session';
import { Button, describe, Field, formatDate, Loading, Notice, PageHeader, Select, useLoad, useSubmit } from '../ui';

const ROLES: Array<[Role, string]> = [['member', 'Member'], ['owner', 'Owner']];

export function Users() {
  const { session } = useSession();
  // Behind StudioHub, people and their roles are managed there: this page only shows them.
  const isOwner = session.user.role === 'owner' && !HUB;
  const [users, reload] = useLoad(() => api<{ data: User[] }>('/users'));
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const act = async (action: () => Promise<unknown>) => {
    setError(null);
    try {
      await action();
      reload();
    } catch (e) {
      setError(describe(e));
    }
  };
  const remove = (user: User) => {
    if (!confirm(`Remove ${user.name || user.email}? They'll be logged out and can't log in again.`)) return;
    void act(() => api(`/users/${user.id}`, 'DELETE'));
  };

  return (
    <>
      <PageHeader
        title="Users"
        intro="People who can log in to Forms. Owners also manage logins and API keys."
        actions={isOwner && !adding && <Button variant="primary" onClick={() => setAdding(true)}>Add a person</Button>}
      />
      {HUB && (
        <Notice tone="info">
          People, and whether they're an owner or a member, are managed in StudioHub (Account → People).
        </Notice>
      )}
      {adding && <AddUser onDone={() => { setAdding(false); reload(); }} onCancel={() => setAdding(false)} />}
      {error && <Notice tone="error">{error}</Notice>}
      <Loading result={users}>
        {() =>
          users.state === 'ready' && (
            <table class="table">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Email</th>
                  <th>Role</th>
                  <th>Last login</th>
                  <th aria-label="Actions" />
                </tr>
              </thead>
              <tbody>
                {users.data.data.map((user) => (
                  <tr key={user.id}>
                    <td>{user.name || '—'}</td>
                    <td>{user.email}</td>
                    <td>
                      {isOwner && user.id !== session.user.id ? (
                        <select class="inline-select" value={user.role} aria-label={`Role for ${user.email}`}
                                onChange={(e) => void act(() => api(`/users/${user.id}`, 'PATCH', { role: e.currentTarget.value }))}>
                          {ROLES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                        </select>
                      ) : (
                        <span class={`badge${user.role === 'owner' ? ' badge--accent' : ''}`}>{user.role === 'owner' ? 'Owner' : 'Member'}</span>
                      )}
                    </td>
                    <td>{formatDate(user.last_login_at)}</td>
                    <td class="table__actions">
                      {user.id === session.user.id ? (
                        <span class="muted small">You</span>
                      ) : isOwner ? (
                        <Button variant="danger" onClick={() => remove(user)}>Remove</Button>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )
        }
      </Loading>
    </>
  );
}

function AddUser({ onDone, onCancel }: { onDone: () => void; onCancel: () => void }) {
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [role, setRole] = useState<Role>('member');
  const { busy, error, onSubmit } = useSubmit(async () => {
    await api('/users', 'POST', { name, email, password, role });
    onDone();
  });
  return (
    <form class="card form-card" onSubmit={onSubmit}>
      <h2>Add a person</h2>
      {error && <Notice tone="error">{error}</Notice>}
      <div class="form-grid">
        <Field label="Name" value={name} onValue={setName} required />
        <Field label="Email" type="email" value={email} onValue={setEmail} required />
      </div>
      <div class="form-grid">
        <Field
          label="Starting password"
          type="text"
          value={password}
          onValue={setPassword}
          autoComplete="off"
          hint="Pass it on to them privately. They can change it after logging in."
          required
        />
        <Select label="Role" value={role} onValue={(v) => setRole(v as Role)} options={ROLES} />
      </div>
      <div class="actions">
        <Button type="submit" variant="primary" busy={busy}>Add</Button>
        <Button onClick={onCancel}>Cancel</Button>
      </div>
    </form>
  );
}
