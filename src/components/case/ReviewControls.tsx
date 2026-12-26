'use client';

import { useState } from 'react';
import { apiJson, CaseDetail, CaseDocument } from '@/lib/api';
import { ReviewStatus } from '@/components/ui/status';
import ui from '@/components/ui/ui.module.css';

/** Verify or reject one document. A rejection needs a reason, which the client sees. */
export default function ReviewControls({ doc, otherAccepted, onChange, onError }: {
  doc: CaseDocument;
  otherAccepted: boolean;          // another file for the same request is already accepted
  onChange: (d: CaseDetail) => void;
  onError: (m: string) => void;
}) {
  const [rejecting, setRejecting] = useState(false);
  const [note, setNote] = useState('');
  const [needNew, setNeedNew] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);

  const review = async (decision: 'verified' | 'rejected') => {
    setBusy(true);
    try {
      onChange(await apiJson<CaseDetail>(`/api/v2/documents/${doc.id}/review`, {
        method: 'POST',
        body: JSON.stringify({ decision, note: decision === 'rejected' ? note : null,
                               need_new_file: decision === 'rejected' && otherAccepted ? needNew : null }),
      }));
      setRejecting(false);
      setNote('');
    } catch (e) {
      onError(e instanceof Error ? e.message : 'The review was not saved.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <div className={ui.row}>
        <ReviewStatus status={doc.review_status} />
        {doc.review_status === 'pending' && !rejecting && (
          <>
            <button type="button" className={`${ui.btn} ${ui.good} ${ui.sm}`} disabled={busy} onClick={() => review('verified')}>Verify</button>
            <button type="button" className={`${ui.btn} ${ui.danger} ${ui.sm}`} disabled={busy} onClick={() => setRejecting(true)}>Reject</button>
          </>
        )}
      </div>
      {doc.review_note && <p className={ui.muted} style={{ margin: '6px 0 0' }}>Reason given: {doc.review_note}</p>}
      {rejecting && (
        <div className={ui.stack} style={{ marginTop: 10 }}>
          <div className={ui.field}>
            <label className={ui.label} htmlFor={`reason-${doc.id}`}>Tell the client what to fix</label>
            <textarea id={`reason-${doc.id}`} className={ui.textarea} value={note} onChange={(e) => setNote(e.target.value)}
                      placeholder="e.g. The photo is blurry and the bottom lines are cut off. Please retake it in good light." />
            <span className={ui.hint}>The client sees this message.</span>
          </div>
          {otherAccepted && (
            <fieldset style={{ border: 0, padding: 0, margin: 0 }}>
              <legend className={ui.label} style={{ marginBottom: 6, padding: 0 }}>Another file for this request is already accepted. Do you need a new file?</legend>
              {([[false, 'No, the accepted file is enough'], [true, 'Yes, ask the client for a new file']] as const).map(([v, text]) => (
                <label key={text} style={{ display: 'flex', gap: 8, marginTop: 4, cursor: 'pointer' }}>
                  <input type="radio" name={`need-${doc.id}`} checked={needNew === v} onChange={() => setNeedNew(v)} /> {text}
                </label>
              ))}
            </fieldset>
          )}
          <div className={ui.row}>
            <button type="button" className={`${ui.btn} ${ui.primary} ${ui.sm}`} disabled={busy || !note.trim() || (otherAccepted && needNew === null)} onClick={() => review('rejected')}>
              Send back to client
            </button>
            <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} onClick={() => setRejecting(false)}>Cancel</button>
          </div>
        </div>
      )}
    </>
  );
}
