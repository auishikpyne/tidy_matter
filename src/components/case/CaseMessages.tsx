'use client';

import { useState } from 'react';
import { CaseDetail } from '@/lib/api';
import { roleTitle, sortPeople } from '@/lib/caseTypes';
import MessageThread from '@/components/messages/MessageThread';
import ui from '@/components/ui/ui.module.css';

/** The firm's conversations on this case: one per client. New messages appear at once. */
export default function CaseMessages({ detail, onRead }: { detail: CaseDetail; onRead: () => void }) {
  const all = sortPeople(detail.people);
  // One client per case speaks for everyone on it. Only people who can sign in have a conversation;
  // until someone can, show everyone so the lawyer is told to invite the client.
  const canSignIn = all.filter((p) => p.has_portal_access);
  const people = canSignIn.length ? canSignIn : all;
  const others = canSignIn.length ? all.filter((p) => !p.has_portal_access) : [];
  const client = canSignIn[0];
  // Start with the client who wrote last and is waiting, else the first one who can sign in.
  const start = people.find((p) => p.unread_messages > 0) ?? people[0];
  const [personId, setPersonId] = useState(start?.id);
  const person = people.find((p) => p.id === personId);

  return (
    <section className={ui.card} aria-labelledby="messages-heading">
      <div className={ui.cardHeader}>
        <div>
          <h2 id="messages-heading" className={ui.h2}>Messages</h2>
        </div>
      </div>

      {people.length > 1 && (
        <div className={ui.row} role="tablist" aria-label="Conversation with" style={{ gap: 8, marginBottom: 14 }}>
          {people.map((p) => (
            <button key={p.id} type="button" role="tab" aria-selected={p.id === personId}
                    className={`${ui.btn} ${ui.sm} ${p.id === personId ? ui.primary : ui.secondary}`}
                    onClick={() => setPersonId(p.id)}>
              {p.full_name}
              <span style={{ fontWeight: 400, opacity: 0.75 }}>· {roleTitle(p.role)}</span>
              {p.unread_messages > 0 && p.id !== personId && (
                <span aria-label={`${p.unread_messages} new`} style={{
                  minWidth: 18, height: 18, padding: '0 5px', borderRadius: 999, background: 'var(--bad)', color: '#fff',
                  fontSize: 11, fontWeight: 700, display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                }}>{p.unread_messages}</span>
              )}
            </button>
          ))}
        </div>
      )}

      {others.length > 0 && client && (
        <p className={ui.hint} style={{ margin: '0 0 12px' }}>
          {others.map((p) => p.full_name).join(' and ')} {others.length > 1 ? 'have' : 'has'} no sign-in of their own.
          {' '}{client.full_name} handles the portal for this case, so message {client.full_name.split(' ')[0]}.
        </p>
      )}

      {person && (
        <MessageThread
          key={person.id}
          url={`/api/v2/cases/${detail.case.id}/messages/${person.id}`}
          me="firm"
          emptyText={`No messages with ${person.full_name.split(' ')[0]} yet.`}
          blockedText={person.has_portal_access ? undefined
            : `${person.full_name} cannot sign in yet. Invite them from the People tab, then you can message them here.`}
          onLoaded={onRead}
        />
      )}
    </section>
  );
}
