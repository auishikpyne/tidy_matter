'use client';

import { useCallback, useEffect, useState } from 'react';
import { apiJson } from '@/lib/api';
import { Badge, formatDate } from '@/components/ui/status';
import ui from '@/components/ui/ui.module.css';

type Role = 'admin' | 'attorney' | 'paralegal';

interface Member {
  user_id: string;
  full_name: string;
  email: string | null;
  role: Role;
  role_name: string;
  active: boolean;
  signed_in: boolean;
  invited_at: string | null;
  is_me: boolean;
}

interface Team {
  firm_name: string;
  can_manage: boolean;
  members: Member[];
}

const ROLES: { value: Role; label: string; hint: string }[] = [
  { value: 'attorney', label: 'Attorney', hint: 'Works on cases and approves for filing.' },
  { value: 'paralegal', label: 'Paralegal', hint: 'Works on cases. Cannot approve strategy or filing.' },
  { value: 'admin', label: 'Admin', hint: 'An attorney who can also add and remove people.' },
];

/** The firm's team: who has access. Admins invite people and remove access. Kept simple on purpose. */
export default function TeamPage() {
  const [team, setTeam] = useState<Team | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<Role>('attorney');
  const [removing, setRemoving] = useState<string | null>(null);

  const load = useCallback(() => {
    apiJson<Team>('/api/v2/team').then(setTeam).catch((e: Error) => setError(e.message));
  }, []);
  useEffect(() => { load(); }, [load]);

  const act = async (key: string, path: string, body: object | undefined, success: string) => {
    setBusy(key);
    setError(null);
    setDone(null);
    try {
      setTeam(await apiJson<Team>(path, { method: 'POST', body: body ? JSON.stringify(body) : undefined }));
      setDone(success);
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Not saved. Try again.');
      load();   // a refused or half-done step (for example the email failed) shows the real state
      return false;
    } finally {
      setBusy(null);
    }
  };

  const invite = async (e: React.FormEvent) => {
    e.preventDefault();
    const ok = await act('invite', '/api/v2/team/invite', { full_name: name, email, role },
      `Invited ${name.trim()}. They get an email with a sign-in link.`);
    if (ok) { setName(''); setEmail(''); setRole('attorney'); }
  };

  const active = team?.members.filter((m) => m.active) ?? [];
  const removed = team?.members.filter((m) => !m.active) ?? [];

  return (
    <div className={`${ui.page} ${ui.narrow}`}>
      <div className={ui.pageHeader}>
        <div>
          <h1 className={ui.h1}>Team</h1>
        </div>
      </div>

      <div className={ui.stack}>
        {error && <p className={ui.error} role="alert">{error}</p>}
        {done && <p className={ui.notice} role="status">{done}</p>}

        <section className={ui.card} aria-labelledby="team-heading">
          <h2 id="team-heading" className={ui.h2} style={{ marginBottom: 4 }}>Members</h2>
          {!team && !error && <p className={ui.muted}>Loading…</p>}
          <ul className={ui.list}>
            {active.map((m) => (
              <li key={m.user_id} className={ui.listItem}>
                <div className={ui.spread} style={{ alignItems: 'flex-start' }}>
                  <div style={{ minWidth: 0 }}>
                    <div style={{ fontWeight: 600 }}>{m.full_name}{m.is_me && <span className={ui.hint}> (you)</span>}</div>
                    <div className={ui.hint} style={{ overflowWrap: 'anywhere' }}>{m.email}</div>
                  </div>
                  <div className={ui.row} style={{ justifyContent: 'flex-end' }}>
                    <Badge tone="neutral">{m.role_name}</Badge>
                    {!m.signed_in && <Badge tone="warn">Not signed in yet</Badge>}
                  </div>
                </div>
                {!m.signed_in && m.invited_at && (
                  <p className={ui.hint} style={{ margin: '6px 0 0' }}>Invited {formatDate(m.invited_at)}.</p>
                )}
                {team?.can_manage && !m.is_me && (
                  removing === m.user_id ? (
                    <div className={ui.stackSm} style={{ marginTop: 10 }}>
                      <p className={ui.warning} style={{ margin: 0 }}>
                        {m.full_name} will no longer be able to sign in or see any case. Their past work stays on the cases.
                      </p>
                      <div className={ui.row}>
                        <button type="button" className={`${ui.btn} ${ui.danger} ${ui.sm}`} disabled={busy !== null}
                                onClick={async () => { if (await act(m.user_id, `/api/v2/team/${m.user_id}/remove`, undefined, `${m.full_name} no longer has access.`)) setRemoving(null); }}>
                          {busy === m.user_id ? 'Removing…' : 'Yes, remove access'}
                        </button>
                        <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} onClick={() => setRemoving(null)}>Cancel</button>
                      </div>
                    </div>
                  ) : (
                    <div className={ui.row} style={{ marginTop: 10 }}>
                      <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} disabled={busy !== null}
                              onClick={() => act(`link-${m.user_id}`, `/api/v2/team/${m.user_id}/send-link`, undefined, `Sign-in link sent to ${m.email}.`)}>
                        {busy === `link-${m.user_id}` ? 'Sending…' : 'Send sign-in link'}
                      </button>
                      <button type="button" className={`${ui.btn} ${ui.danger} ${ui.sm}`} disabled={busy !== null}
                              onClick={() => { setRemoving(m.user_id); setDone(null); }}>
                        Remove access
                      </button>
                    </div>
                  )
                )}
              </li>
            ))}
          </ul>
          {removed.length > 0 && (
            <p className={ui.hint} style={{ margin: '12px 0 0' }}>
              No access any more: {removed.map((m) => m.full_name).join(', ')}. To give it back, invite them again.
            </p>
          )}
        </section>

        {team?.can_manage ? (
          <section className={ui.card} aria-labelledby="invite-heading">
            <h2 id="invite-heading" className={ui.h2} style={{ marginBottom: 12 }}>Invite someone</h2>
            <form onSubmit={invite} className={ui.stack}>
              <label className={ui.field}>
                <span className={ui.label}>Name</span>
                <input className={ui.input} value={name} onChange={(e) => setName(e.target.value)} maxLength={200} autoComplete="off" required />
              </label>
              <label className={ui.field}>
                <span className={ui.label}>Work email</span>
                <input className={ui.input} type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="off" required />
              </label>
              <label className={ui.field}>
                <span className={ui.label}>Role</span>
                <select className={ui.select} value={role} onChange={(e) => setRole(e.target.value as Role)}>
                  {ROLES.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
                </select>
              </label>
              <div>
                <button type="submit" className={`${ui.btn} ${ui.primary}`} disabled={busy !== null || !name.trim() || !email.trim()}>
                  {busy === 'invite' ? 'Sending invitation…' : 'Send invitation'}
                </button>
              </div>
            </form>
          </section>
        ) : team && (
          <p className={ui.info}>Only an admin can invite people or remove access.</p>
        )}
      </div>
    </div>
  );
}
