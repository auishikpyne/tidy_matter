'use client';

import { useEffect, useMemo, useState } from 'react';
import { apiJson, CaseDetail, CaseDocument } from '@/lib/api';
import { roleTitle, sortPeople } from '@/lib/caseTypes';
import { Badge, formatDate, formatSize, ItemStatus } from '@/components/ui/status';
import AddItemForm from './AddItemForm';
import DocumentCheckPanel from './DocumentCheckPanel';
import DocumentViewer, { ViewerEntry } from './DocumentViewer';
import ReviewControls from './ReviewControls';
import ui from '@/components/ui/ui.module.css';

function DocumentRow({ doc, otherAccepted, onView, onChange, onError }: {
  doc: CaseDocument;
  otherAccepted: boolean;
  onView: () => void;
  onChange: (d: CaseDetail) => void;
  onError: (m: string) => void;
}) {
  // A verified document is one quiet line. Details and the automatic check stay in the viewer.
  const needsAction = doc.review_status !== 'verified';
  return (
    <div className={ui.docRow}>
      <div className={ui.spread} style={{ flexWrap: 'nowrap' }}>
        <div style={{ minWidth: 0 }}>
          <button type="button" className={`${ui.btn} ${ui.link} ${ui.docName}`} onClick={onView}>
            {doc.original_filename}
          </button>
          <span className={ui.hint}> · {formatSize(doc.size_bytes)} · {formatDate(doc.uploaded_at)}</span>
        </div>
        <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} onClick={onView}>View</button>
      </div>
      {needsAction && (
        <>
          <div style={{ marginTop: 8 }}><ReviewControls doc={doc} otherAccepted={otherAccepted} onChange={onChange} onError={onError} /></div>
          <DocumentCheckPanel doc={doc} onChange={onChange} onError={onError} />
        </>
      )}
    </div>
  );
}

/** After gate 2: watch documents arrive and review each one. */
export default function DocumentReview({ detail, onChange }: { detail: CaseDetail; onChange: (d: CaseDetail) => void }) {
  const [error, setError] = useState<string | null>(null);
  const [viewing, setViewing] = useState<string | null>(null);   // document id shown in the viewer
  const people = sortPeople(detail.people);
  const client = detail.people.find((p) => p.has_portal_access);
  // Every document in the order shown on the page, for Previous / Next in the viewer.
  const entries = useMemo<ViewerEntry[]>(() => people.flatMap((person) =>
    detail.checklist.filter((i) => i.person_id === person.id).flatMap((item) =>
      detail.documents.filter((d) => d.checklist_item_id === item.id)
        .map((doc) => ({ doc, itemName: item.name, personName: person.full_name })))),
  [people, detail.checklist, detail.documents]);
  const approval = detail.gates.find((g) => g.gate === 'document_list' && g.decision === 'approved');
  const toReview = detail.documents.filter((d) => d.review_status === 'pending').length;

  // While an automatic check is running, refresh every few seconds to show its result.
  const checking = detail.documents.some((d) => d.check_status === 'pending' && !d.check_stuck);
  const caseId = detail.case.id;
  useEffect(() => {
    if (!checking) return;
    const t = setInterval(() => { apiJson<CaseDetail>(`/api/v2/cases/${caseId}`).then(onChange).catch(() => {}); }, 5000);
    return () => clearInterval(t);
  }, [checking, caseId, onChange]);

  return (
    <section className={ui.card} aria-labelledby="docs-heading">
      <div className={ui.cardHeader}>
        <div>
          <h2 id="docs-heading" className={ui.h2}>Documents</h2>
          {approval && (
            <p className={ui.muted} style={{ margin: '4px 0 0' }}>
              List approved by {approval.decided_by ?? 'a colleague'} on {formatDate(approval.decided_at)}.
            </p>
          )}
        </div>
        {/* While the client is still sending, say so: "nothing to review" would sound finished. */}
        {toReview ? <Badge tone="info">{`${toReview} to review`}</Badge>
          : detail.workflow?.step === 'document_collection' ? <Badge tone="neutral">Waiting for the client</Badge>
          : <Badge tone="ok">Nothing to review</Badge>}
      </div>
      {error && <p className={ui.error} role="alert" style={{ marginBottom: 12 }}>{error}</p>}

      {people.map((person) => {
        const items = detail.checklist.filter((i) => i.person_id === person.id);
        if (items.length === 0) return null;
        return (
          <div key={person.id} style={{ marginBottom: 20 }}>
            <h3 className={ui.h3}>{person.full_name}</h3>
            <p className={ui.hint} style={{ margin: '2px 0 0' }}>
              {roleTitle(person.role)} · {person.submitted_at
                ? `last sent documents on ${formatDate(person.submitted_at)}`
                : person.has_portal_access ? 'has not sent documents yet'
                  : client ? `uploaded by ${client.full_name} (no sign-in of their own)` : 'no one on this case can upload yet'}
            </p>
            <ul className={ui.list}>
              {items.map((item) => {
                const docs = detail.documents.filter((d) => d.checklist_item_id === item.id);
                return (
                  <li key={item.id} className={ui.listItem}>
                    <div className={ui.spread} style={{ marginBottom: docs.length ? 4 : 0 }}>
                      <div className={ui.row} style={{ gap: 8 }}>
                        <span style={{ fontWeight: 600 }}>{item.name}</span>
                        {!item.required && <span className={ui.hint}>if applicable</span>}
                      </div>
                      <ItemStatus status={item.status} audience="staff" />
                    </div>
                    <div>
                      {docs.map((doc) => (
                        <DocumentRow key={doc.id} doc={doc} otherAccepted={docs.some((d) => d.id !== doc.id && d.review_status === 'verified')}
                                     onView={() => setViewing(doc.id)} onChange={onChange} onError={setError} />
                      ))}
                    </div>
                  </li>
                );
              })}
            </ul>
          </div>
        );
      })}
      <AddItemForm detail={detail} onChange={onChange} />
      {viewing && (
        <DocumentViewer entries={entries} startId={viewing} onClose={() => setViewing(null)} onChange={onChange} />
      )}
    </section>
  );
}
