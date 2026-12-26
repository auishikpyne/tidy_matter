'use client';

import { Fragment, useCallback, useEffect, useState } from 'react';
import { apiJson, IntakeFact, IntakeField, IntakeSummary } from '@/lib/api';
import { roleTitle } from '@/lib/caseTypes';
import { Badge, formatDate } from '@/components/ui/status';
import ui from '@/components/ui/ui.module.css';

const STATUS: Record<IntakeSummary['status'], ['neutral' | 'info' | 'ok', string]> = {
  not_started: ['neutral', 'Not started'],
  in_progress: ['info', 'In progress'],
  complete: ['ok', 'Finished'],
};
const QUESTION_STATE: Record<string, ['neutral' | 'ok' | 'warn', string]> = {
  answered: ['ok', 'Answered'],
  waiting: ['neutral', 'Not answered yet'],
  unclear: ['warn', 'Unclear: ask the client'],
};
const FLAG_CLASS = { danger: ui.error, warning: ui.warning, info: ui.info };

function FactRow({ fact, onReview, busy }: { fact: IntakeFact; onReview: (f: IntakeFact, d: 'verified' | 'rejected') => void; busy: boolean }) {
  // "Wrong" asks once, inside the row (browser pop-ups can be blocked and look out of place).
  const [confirming, setConfirming] = useState(false);
  return (
    <tr>
      <td style={{ width: '28%' }}>{fact.label}</td>
      <td style={{ width: '18%', fontWeight: 600, textDecoration: fact.status === 'rejected' ? 'line-through' : undefined }}>
        {fact.display}
      </td>
      <td>
        {fact.by_firm
          ? <span className={ui.muted}>Entered by {fact.verified_by ?? 'the firm'}: {fact.quote}</span>
          : <span className={ui.muted} title={fact.reply ?? undefined}>&ldquo;{fact.quote}&rdquo;</span>}
      </td>
      <td style={{ width: 190, textAlign: 'right' }}>
        {fact.status === 'proposed' && confirming ? (
          <span style={{ display: 'block' }}>
            <span className={`${ui.small} ${ui.muted}`} style={{ display: 'block', marginBottom: 6 }}>
              Mark as wrong? Check this with the client.
            </span>
            <span className={ui.row} style={{ justifyContent: 'flex-end', gap: 6 }}>
              <button type="button" className={`${ui.btn} ${ui.danger} ${ui.sm}`} disabled={busy} onClick={() => onReview(fact, 'rejected')}>
                Yes, wrong
              </button>
              <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} disabled={busy} onClick={() => setConfirming(false)}>
                Cancel
              </button>
            </span>
          </span>
        ) : fact.status === 'proposed' ? (
          <span className={ui.row} style={{ justifyContent: 'flex-end', gap: 6 }}>
            <button type="button" className={`${ui.btn} ${ui.good} ${ui.sm}`} disabled={busy} onClick={() => onReview(fact, 'verified')}>
              Correct
            </button>
            <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} disabled={busy} onClick={() => setConfirming(true)}>
              Wrong
            </button>
          </span>
        ) : (
          <span title={[fact.verified_by && `By ${fact.verified_by}`, fact.verified_at && formatDate(fact.verified_at)].filter(Boolean).join(', ') || undefined}>
            <Badge tone={fact.status === 'verified' ? 'ok' : 'bad'}>{fact.status === 'verified' ? 'Correct' : 'Wrong'}</Badge>
          </span>
        )}
      </td>
    </tr>
  );
}

/** The firm enters a missing answer or corrects one, and says where it comes from. The client's own answer is kept on record. */
function EnterAnswer({ fields, busy, onSave }: {
  fields: IntakeField[]; busy: boolean; onSave: (field: string, value: string, note: string) => Promise<boolean>;
}) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState(fields.length === 1 ? fields[0].field : '');
  const [value, setValue] = useState('');
  const [note, setNote] = useState('');
  const f = fields.find((x) => x.field === name);
  if (!open) return <button type="button" className={ui.link} onClick={() => setOpen(true)}>Enter or correct an answer</button>;
  const close = () => { setOpen(false); setName(fields.length === 1 ? fields[0].field : ''); setValue(''); setNote(''); };
  return (
    <form className={ui.stackSm} style={{ maxWidth: 460, fontWeight: 400 }}
          onSubmit={async (e) => { e.preventDefault(); if (await onSave(name, value, note)) close(); }}>
      {fields.length > 1 && (
        <label className={ui.field}>
          <span className={ui.label}>Which answer?</span>
          <select className={ui.select} value={name} onChange={(e) => { setName(e.target.value); setValue(''); }}>
            <option value="">Choose…</option>
            {fields.map((x) => <option key={x.field} value={x.field}>{x.label}</option>)}
          </select>
        </label>
      )}
      {f && (
        <label className={ui.field}>
          <span className={ui.label}>{f.label}</span>
          {f.options.length > 0 ? (
            <select className={ui.select} value={value} onChange={(e) => setValue(e.target.value)}>
              <option value="">Choose…</option>
              {f.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            </select>
          ) : (
            <input className={ui.input} type={f.kind === 'date' ? 'date' : 'text'} value={value} maxLength={500}
                   inputMode={f.kind === 'int' || f.kind === 'money' ? 'numeric' : undefined} onChange={(e) => setValue(e.target.value)} />
          )}
        </label>
      )}
      {f && (
        <label className={ui.field}>
          <span className={ui.label}>Where do you have it from?</span>
          <input className={ui.input} value={note} maxLength={500} placeholder="For example: phone call with the client on Dec 3"
                 onChange={(e) => setNote(e.target.value)} />
        </label>
      )}
      <div className={ui.row} style={{ gap: 8 }}>
        <button type="submit" className={`${ui.btn} ${ui.primary} ${ui.sm}`} disabled={busy || !f || !value.trim() || note.trim().length < 3}>Save</button>
        <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} onClick={close}>Cancel</button>
      </div>
    </form>
  );
}

// What the client told the AI interviewer, as facts with their exact words.
// Nothing is used for the case until a person marks it correct.
export default function IntakeAnswers({ caseId, onReviewed }: { caseId: string; onReviewed?: () => void }) {
  const [data, setData] = useState<IntakeSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirmAll, setConfirmAll] = useState(false);

  const load = useCallback(() => {
    apiJson<IntakeSummary>(`/api/v2/cases/${caseId}/intake`).then(setData).catch((e: Error) => setError(e.message));
  }, [caseId]);
  useEffect(() => { load(); }, [load]);

  const review = async (fact: IntakeFact, decision: 'verified' | 'rejected') => {
    setBusy(true);
    setError(null);
    try {
      setData(await apiJson<IntakeSummary>(`/api/v2/facts/${fact.id}/review`, { method: 'POST', body: JSON.stringify({ decision }) }));
      onReviewed?.();  // the document list waits until every answer is checked
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not save the review.');
    } finally {
      setBusy(false);
    }
  };

  const enter = async (field: string, value: string, note: string) => {
    setBusy(true);
    setError(null);
    try {
      setData(await apiJson<IntakeSummary>(`/api/v2/cases/${caseId}/intake/answer`, {
        method: 'POST', body: JSON.stringify({ field, value, note }),
      }));
      onReviewed?.();
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not save the answer.');
      return false;
    } finally {
      setBusy(false);
    }
  };

  // Every answer on screen still waiting for a check.
  const toCheck = data ? data.questions.flatMap((q) => q.facts).filter((f) => f.status === 'proposed') : [];

  const verifyAll = async () => {
    setBusy(true);
    setError(null);
    try {
      setData(await apiJson<IntakeSummary>(`/api/v2/cases/${caseId}/intake/verify-all`, {
        method: 'POST', body: JSON.stringify({ fact_ids: toCheck.map((f) => f.id) }),
      }));
      setConfirmAll(false);
      onReviewed?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not save the review.');
    } finally {
      setBusy(false);
    }
  };

  if (!data) {
    return (
      <section className={ui.card}>
        <h2 className={ui.h2}>Interview answers</h2>
        {error ? <p className={ui.error} role="alert" style={{ marginTop: 12 }}>{error}</p> : <p className={ui.muted} style={{ marginTop: 8 }}>Loading…</p>}
      </section>
    );
  }

  const [tone, label] = STATUS[data.status];
  const people = Array.from(new Map(data.messages.map((m) => [m.person_id, m])).values());

  return (
    <section className={ui.card}>
      <div className={ui.cardHeader}>
        <div>
          <h2 className={ui.h2}>Interview answers</h2>
        </div>
        <Badge tone={tone}>{label}</Badge>
      </div>

      {error && <p className={ui.error} role="alert" style={{ marginBottom: 12 }}>{error}</p>}

      {toCheck.length > 1 && (
        <div className={ui.row} style={{ justifyContent: 'flex-end', marginBottom: 12 }}>
          {confirmAll ? (
            <>
              <span className={ui.muted}>Mark all {toCheck.length} answers as correct?</span>
              <button type="button" className={`${ui.btn} ${ui.good} ${ui.sm}`} disabled={busy} onClick={verifyAll}>
                Yes, all correct
              </button>
              <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} disabled={busy} onClick={() => setConfirmAll(false)}>
                Cancel
              </button>
            </>
          ) : (
            <button type="button" className={`${ui.btn} ${ui.good} ${ui.sm}`} disabled={busy} onClick={() => setConfirmAll(true)}>
              Mark all correct
            </button>
          )}
        </div>
      )}

      {data.status === 'not_started' ? (
        <p className={ui.empty}>The client has not started the interview yet. It begins when they first sign in.</p>
      ) : (
        <div className={ui.stack}>
          {data.flags.length > 0 && (
            <div className={ui.stackSm}>
              <h3 className={ui.h3}>For the attorney</h3>
              {data.flags.map((f) => (
                <div key={f.code} className={FLAG_CLASS[f.tone]}>
                  {f.label}
                  {(f.code === 'client_question' ? data.client_questions
                    : f.code === 'earlier_answer_changed' ? data.corrections : []).map((q) => (
                    <p key={q.id} style={{ margin: '4px 0 0', overflowWrap: 'anywhere' }}>{q.full_name}: &ldquo;{q.body}&rdquo;</p>
                  ))}
                </div>
              ))}
            </div>
          )}

          <div className={ui.tableWrap}>
            <table className={ui.table}>
              <thead>
                <tr><th>Fact</th><th>Answer</th><th>Client&rsquo;s words</th><th style={{ textAlign: 'right' }}>Check</th></tr>
              </thead>
              <tbody>
                {data.questions.map((q) => {
                  const [qTone, qLabel] = QUESTION_STATE[q.state];
                  return (
                    <Fragment key={q.id}>
                      <tr className={ui.groupRow}>
                        <td colSpan={4}>
                          <span className={ui.spread}>
                            <span>{q.label}</span>
                            {q.state !== 'answered' && <Badge tone={qTone}>{qLabel}</Badge>}
                          </span>
                        </td>
                      </tr>
                      {q.facts.map((f) => <FactRow key={f.id} fact={f} onReview={review} busy={busy} />)}
                      {data.status === 'complete' && (
                        <tr><td colSpan={4}><EnterAnswer fields={q.fields} busy={busy} onSave={enter} /></td></tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>

          {people.map((p) => (
            <details key={p.person_id}>
              <summary className={ui.h3} style={{ cursor: 'pointer' }}>
                Full conversation with {p.full_name} ({roleTitle(p.role).toLowerCase()})
              </summary>
              <ol className={ui.list} style={{ marginTop: 8 }}>
                {data.messages.filter((m) => m.person_id === p.person_id).map((m) => (
                  <li key={m.id} className={ui.listItem} style={{ padding: '8px 0' }}>
                    <span className={`${ui.small} ${ui.muted}`}>{m.sender === 'client' ? p.full_name : 'Assistant'}</span>
                    <div style={{ whiteSpace: 'pre-wrap', fontWeight: m.sender === 'client' ? 600 : 400 }}>{m.body}</div>
                  </li>
                ))}
              </ol>
            </details>
          ))}
        </div>
      )}
    </section>
  );
}
