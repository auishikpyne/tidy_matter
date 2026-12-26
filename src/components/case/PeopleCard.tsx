'use client';

import { useState } from 'react';
import { apiJson, CaseDetail, Person } from '@/lib/api';
import { Badge, formatDate } from '@/components/ui/status';
import { roleTitle, sortPeople } from '@/lib/caseTypes';
import ui from '@/components/ui/ui.module.css';

/** The people on the case and their access to the client portal. */
export default function PeopleCard({ detail, onChange }: { detail: CaseDetail; onChange: (d: CaseDetail) => void }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<{ kind: 'error' | 'notice'; text: string } | null>(null);
  const [editing, setEditing] = useState<string | null>(null);     // the person whose email is being edited
  const people = sortPeople(detail.people);

  const invite = async (p: Person) => {
    setBusy(p.id);
    setMessage(null);
    try {
      const next = await apiJson<CaseDetail>(`/api/v2/cases/${detail.case.id}/people/${p.id}/invite`, { method: 'POST' });
      onChange(next);
      setMessage({ kind: 'notice', text: `Sign-in email sent to ${p.email}.` });
    } catch (e) {
      setMessage({ kind: 'error', text: e instanceof Error ? e.message : 'The invitation failed.' });
    } finally {
      setBusy(null);
    }
  };

  const saveEmail = async (p: Person, email: string) => {
    setBusy(p.id);
    setMessage(null);
    try {
      const next = await apiJson<CaseDetail>(`/api/v2/cases/${detail.case.id}/people/${p.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ email }),
      });
      onChange(next);
      setEditing(null);
      const lostAccess = p.has_portal_access && email.trim().toLowerCase() !== p.email;
      setMessage({
        kind: 'notice',
        text: lostAccess
          ? `Email changed. The old address can no longer sign in. Invite ${p.full_name} again to send a sign-in email to the new address.`
          : `Email saved for ${p.full_name}.`,
      });
    } catch (e) {
      setMessage({ kind: 'error', text: e instanceof Error ? e.message : 'The email could not be saved.' });
    } finally {
      setBusy(null);
    }
  };

  return (
    <section className={ui.card} aria-labelledby="people-heading">
      <div className={ui.cardHeader}>
        <div>
          <h2 id="people-heading" className={ui.h2}>People</h2>
        </div>
      </div>

      {message && <p className={message.kind === 'error' ? ui.error : ui.notice} role="status" style={{ marginBottom: 12 }}>{message.text}</p>}

      <ul className={ui.list}>
        {people.map((p) => (
          <li key={p.id} className={ui.listItem}>
            <div className={ui.spread} style={{ alignItems: 'flex-start' }}>
              <div style={{ flex: '1 1 260px', minWidth: 0 }}>
                <p className={ui.h3} style={{ margin: 0 }}>{p.full_name}</p>
                <p className={ui.muted} style={{ margin: '2px 0 0' }}>
                  <strong style={{ fontWeight: 600, color: 'var(--ink-2)' }}>{roleTitle(p.role)}</strong>
                </p>
                {editing === p.id ? (
                  <EmailForm
                    person={p}
                    onSave={(email) => saveEmail(p, email)}
                    onCancel={() => setEditing(null)}
                    saving={busy === p.id}
                  />
                ) : (
                  <p className={ui.muted} style={{ margin: '2px 0 0', overflowWrap: 'anywhere' }}>
                    {p.email ?? <span style={{ color: 'var(--warn)' }}>No email on file, so they cannot be invited yet.</span>}
                    {' '}
                    <button type="button" className={`${ui.btn} ${ui.link}`} style={{ fontSize: 13 }}
                      disabled={busy !== null} onClick={() => { setEditing(p.id); setMessage(null); }}>
                      {p.email ? 'Change email' : 'Add email'}
                    </button>
                  </p>
                )}
              </div>
              <div className={ui.row} style={{ flex: '0 0 auto' }}>
                {p.has_portal_access
                  ? <Badge tone="ok">Invited {formatDate(p.invited_at)}</Badge>
                  : <Badge tone="neutral">Not invited</Badge>}
                {p.email && editing !== p.id && (
                  <button
                    type="button"
                    className={`${ui.btn} ${ui.secondary} ${ui.sm}`}
                    disabled={busy !== null}
                    onClick={() => invite(p)}
                  >
                    {busy === p.id ? 'Sending…' : p.has_portal_access ? 'Resend sign-in email' : 'Invite to portal'}
                  </button>
                )}
              </div>
            </div>
          </li>
        ))}
      </ul>

    </section>
  );
}

/** Add or correct one person's email, inline in their row. */
function EmailForm({ person, onSave, onCancel, saving }: {
  person: Person; onSave: (email: string) => void; onCancel: () => void; saving: boolean;
}) {
  const [email, setEmail] = useState(person.email ?? '');
  const inputId = `email-${person.id}`;
  return (
    <form
      className={ui.stackSm}
      style={{ marginTop: 8 }}
      onSubmit={(e) => { e.preventDefault(); onSave(email); }}
    >
      <label className={ui.field} htmlFor={inputId}>
        <span className={ui.label}>Email for {person.full_name}</span>
        <input id={inputId} className={ui.input} type="email" autoComplete="off" required autoFocus
          value={email} onChange={(e) => setEmail(e.target.value)} placeholder="name@example.com" />
      </label>
      {person.has_portal_access && (
        <p className={ui.warning}>
          {person.full_name} can already sign in with {person.email}. A new email removes that access, and you then invite the new address.
        </p>
      )}
      <div className={ui.row}>
        <button type="submit" className={`${ui.btn} ${ui.primary} ${ui.sm}`} disabled={saving || !email.trim()}>
          {saving ? 'Saving…' : 'Save email'}
        </button>
        <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} disabled={saving} onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}
