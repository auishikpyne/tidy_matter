'use client';

import { useEffect, useState } from 'react';
import { apiJson, CaseDetail, CrossMatch, CrossMatchCheck } from '@/lib/api';
import { roleTitle } from '@/lib/caseTypes';
import { Badge, formatDate } from '@/components/ui/status';
import ui from '@/components/ui/ui.module.css';

const RESULT: Record<CrossMatchCheck['result'], [React.ComponentProps<typeof Badge>['tone'], string]> = {
  differs: ['bad', 'Differs'],
  check: ['warn', 'Check'],
  matches: ['ok', 'Matches'],
  not_enough: ['neutral', 'One source'],
};

const cell = { padding: '12px 14px', verticalAlign: 'top' } as const;

/** Agent 4: the same detail across the case record, the interview and the documents. Code only; the lawyer decides. */
export default function CrossMatchPanel({ detail }: { detail: CaseDetail }) {
  const [data, setData] = useState<CrossMatch | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const caseId = detail.case.id;
  // Compare again whenever a document arrives, is checked, or is reviewed.
  const docsKey = detail.documents.map((d) => `${d.id}:${d.check_status}:${d.review_status}`).join('|');

  useEffect(() => {
    apiJson<CrossMatch>(`/api/v2/cases/${caseId}/crossmatch`).then(setData).catch((e: Error) => setError(e.message));
  }, [caseId, docsKey]);

  const fromDocuments = data?.checks.some((c) => c.readings.some((r) => r.file)) ?? false;
  const rows = data?.checks.filter((c) => c.readings.length > 0) ?? [];
  const waiting = data?.checks.filter((c) => c.readings.length === 0) ?? [];
  const differs = data?.counts.differs ?? 0;
  const check = data?.counts.check ?? 0;
  const toLook = data?.counts.to_look_at ?? 0;

  return (
    <section className={ui.card} aria-labelledby="crossmatch-heading">
      <div className={ui.cardHeader}>
        <div>
          <h2 id="crossmatch-heading" className={ui.h2}>Do the details match?</h2>
        </div>
        {data && fromDocuments && (toLook > 0 ? <Badge tone={differs > 0 ? 'bad' : 'warn'}>{toLook} to look at</Badge>
          : differs + check > 0 ? <Badge tone="ok">All looked at</Badge>
          : <Badge tone="ok">No differences</Badge>)}
      </div>

      {!data && <p className={error ? ui.error : ui.muted} style={{ margin: 0 }}>{error ?? 'Comparing details…'}</p>}
      {data && !fromDocuments && (
        <p className={ui.muted} style={{ margin: 0 }}>Nothing to compare yet. Details are compared as the documents arrive.</p>
      )}

      {data && fromDocuments && toLook === 0 && !open && (
        <div className={ui.spread}>
          <p className={ui.muted} style={{ margin: 0 }}>
            {differs + check > 0 ? 'Every difference has been looked at.' : 'The documents agree with each other and with the case record.'}
          </p>
          <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} onClick={() => setOpen(true)}>
            Show {rows.length} details
          </button>
        </div>
      )}

      {data && fromDocuments && (toLook > 0 || open) && (
        <>
          <div className={ui.tableWrap}>
            <table className={ui.table}>
              <thead>
                <tr>
                  <th style={cell}>Detail</th>
                  <th style={cell}>What each source says</th>
                  <th style={cell}>Result</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((c) => <Row key={c.id} c={c} caseId={caseId} canReview={!!data.can_review} onSaved={setData} />)}
              </tbody>
            </table>
          </div>
          {waiting.length > 0 && (
            <p className={ui.hint} style={{ margin: '10px 0 0' }}>
              Not compared yet: {waiting.map((c) => `${c.title} (${roleTitle(c.role).toLowerCase()})`).join(', ')}.
            </p>
          )}
          {toLook === 0 && (
            <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} style={{ marginTop: 8 }} onClick={() => setOpen(false)}>
              Hide details
            </button>
          )}
        </>
      )}
    </section>
  );
}

/** Dates as "Mar 11, 1994", so a swapped day and month is easy to see. */
function show(c: CrossMatchCheck, value: string): string {
  return c.compare === 'date' && /^\d{4}-\d{2}-\d{2}$/.test(value) ? formatDate(`${value}T12:00:00`) : value;
}

function Row({ c, caseId, canReview, onSaved }: {
  c: CrossMatchCheck; caseId: string; canReview: boolean; onSaved: (d: CrossMatch) => void;
}) {
  const [tone, label] = RESULT[c.result];
  // A file name only where two readings come from the same kind of source.
  const repeated = (s: string) => c.readings.filter((r) => r.source === s).length > 1;
  return (
    <tr>
      <td style={cell}>
        <span style={{ fontWeight: 600 }}>{c.title}</span>
        <span className={ui.hint} style={{ display: 'block' }}>{roleTitle(c.role)}</span>
      </td>
      {/* minWidth: so the Result column's button never squeezes names into broken pieces on a phone */}
      <td style={{ ...cell, overflowWrap: 'anywhere', minWidth: 170 }}>
        {c.readings.map((r, i) => (
          <div key={i} style={{ marginTop: i ? 4 : 0 }}>
            <span style={{ fontWeight: 600 }}>{show(c, r.value)}</span>
            <span className={ui.hint}> · {r.source}{r.file && repeated(r.source) ? ` (${r.file})` : ''}</span>
            {!r.sure && <span className={ui.hint} style={{ color: 'var(--warn)' }}> · not sure, check by hand</span>}
          </div>
        ))}
      </td>
      <td style={cell}>
        <Badge tone={tone}>{label}</Badge>
        {c.result === 'check' && <span className={ui.hint} style={{ display: 'block', marginTop: 4 }}>Extra name part</span>}
        {c.needs_review && <LookedAt c={c} caseId={caseId} canReview={canReview} onSaved={onSaved} />}
      </td>
    </tr>
  );
}

/** Gate 3: a lawyer notes why a detail that needs a look is fine (or what was done). Tied to the values shown. */
function LookedAt({ c, caseId, canReview, onSaved }: {
  c: CrossMatchCheck; caseId: string; canReview: boolean; onSaved: (d: CrossMatch) => void;
}) {
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (c.review) {
    return (
      <p className={ui.hint} style={{ margin: '6px 0 0', overflowWrap: 'anywhere' }}>
        <span style={{ color: 'var(--ok)', fontWeight: 600 }}>✓ Looked at</span> by {c.review.by}, {formatDate(c.review.at)}:
        {' '}{c.review.note}
      </p>
    );
  }
  if (!canReview) {
    return <p className={ui.hint} style={{ margin: '6px 0 0' }}>An attorney looks at this before filing.</p>;
  }
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      onSaved(await apiJson<CrossMatch>(`/api/v2/cases/${caseId}/crossmatch/${c.id}/review`, {
        method: 'POST', body: JSON.stringify({ values_hash: c.values_hash, note }),
      }));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Not saved. Try again.');
    } finally {
      setBusy(false);
    }
  };
  if (!open) {
    return (
      <div style={{ marginTop: 6 }}>
        <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} onClick={() => setOpen(true)}>Mark as looked at</button>
      </div>
    );
  }
  return (
    <div className={ui.stackSm} style={{ marginTop: 8, minWidth: 200 }}>
      <label className={ui.field}>
        <span className={ui.label} style={{ fontSize: 13 }}>Why is this fine, or what did you do?</span>
        <textarea className={ui.textarea} value={note} maxLength={2000} onChange={(e) => setNote(e.target.value)}
                  placeholder="For example: same person; the passport uses another English spelling." />
      </label>
      {error && <p className={ui.error} role="alert" style={{ margin: 0 }}>{error}</p>}
      <div className={ui.row} style={{ gap: 6 }}>
        <button type="button" className={`${ui.btn} ${ui.primary} ${ui.sm}`} disabled={busy || !note.trim()} onClick={save}>
          {busy ? 'Saving…' : 'Save note'}
        </button>
        <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} onClick={() => { setOpen(false); setNote(''); setError(null); }}>
          Cancel
        </button>
      </div>
    </div>
  );
}
