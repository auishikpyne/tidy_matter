'use client';

import { useCallback, useEffect, useState } from 'react';
import { apiDownload, apiJson, Filing, FilingLine } from '@/lib/api';
import { formatDate } from '@/components/ui/status';
import BoxesLeft from './BoxesLeft';
import ui from '@/components/ui/ui.module.css';

type Tab = FilingLine['tab'];
const TAB_NAME: Record<Tab, string> = { interview: 'Interview answers', strategy: 'Strategy', documents: 'Documents', forms: 'Forms' };

/**
 * Gate 3: the final checklist (code decides each line) and the lawyer's approval for filing.
 * The approval counts only while the package is exactly the one approved. Tidy Matter never files: the lawyer does.
 */
export default function FilingPanel({ caseId, goTo, onChange }: {
  caseId: string;
  goTo: (tab: Tab) => void;
  onChange: () => void;
}) {
  const [view, setView] = useState<Filing | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<'approve' | 'withdraw' | 'pdf' | null>(null);
  const [tick, setTick] = useState(false);
  const [note, setNote] = useState('');
  const [withdrawing, setWithdrawing] = useState(false);
  const [reason, setReason] = useState('');

  // keepError: after a refused approval, show what changed without hiding why it was refused.
  const load = useCallback((keepError = false) => {
    apiJson<Filing>(`/api/v2/cases/${caseId}/filing`)
      .then((v) => { setView(v); if (!keepError) setError(null); })
      .catch((e: Error) => setError(e.message));
  }, [caseId]);
  useEffect(() => { load(); }, [load]);

  const act = async (kind: 'approve' | 'withdraw', path: string, body: object) => {
    setBusy(kind);
    setError(null);
    try {
      setView(await apiJson<Filing>(path, { method: 'POST', body: JSON.stringify(body) }));
      setTick(false); setNote(''); setWithdrawing(false); setReason('');
      onChange();          // the case header and tabs show the new state
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Not saved. Try again.');
      load(true);          // show what changed, if anything did, and keep the reason on screen
    } finally {
      setBusy(null);
    }
  };

  const download = async (formId: string, name: string, version: 'current' | 'approved' = 'current') => {
    setBusy('pdf');
    setError(null);
    try { await apiDownload(`/api/v2/cases/${caseId}/forms/${formId}/pdf?version=${version}`, `${name}.pdf`); }
    catch (e) { setError(e instanceof Error ? e.message : 'The PDF could not be made.'); }
    finally { setBusy(null); }
  };

  if (!view) {
    return (
      <section className={ui.card}>
        <h2 className={ui.h2}>Final review</h2>
        <p className={error ? ui.error : ui.muted} role={error ? 'alert' : 'status'} style={{ marginTop: 12 }}>
          {error ?? 'Checking the package…'}
        </p>
      </section>
    );
  }

  const ap = view.approval;
  const open = view.lines.filter((l) => !l.ok).length;
  const forms = view.lines.filter((l) => l.id.startsWith('form_')).map((l) => ({
    id: l.id.slice('form_'.length), name: l.label.split(':')[0],
  }));

  return (
    <div className={ui.stack}>
      <section className={ui.card} aria-labelledby="filing-heading">
        <div className={ui.cardHeader}>
          <div>
            <h2 id="filing-heading" className={ui.h2}>Final review</h2>
            <p className={ui.muted} style={{ margin: '4px 0 0' }}>
              Tidy Matter never files: you file with USCIS.
            </p>
          </div>
          <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} onClick={() => load()} disabled={busy !== null}>Check again</button>
        </div>

        {error && <p className={ui.error} role="alert" style={{ marginBottom: 12 }}>{error}</p>}

        <ul className={ui.list} aria-label="Before filing">
          {view.lines.map((l) => (
            <li key={l.id} className={ui.listItem} style={{ display: 'flex', gap: 12, alignItems: 'flex-start' }}>
              <span role="img" aria-label={l.ok ? 'Done' : 'Not done'}
                    style={{ fontWeight: 700, width: 18, flex: 'none', color: l.ok ? 'var(--ok)' : 'var(--bad)' }}>
                {l.ok ? '✓' : '✕'}
              </span>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div className={ui.spread}>
                  <span style={{ fontWeight: 600 }}>{l.label}</span>
                  {!l.ok && (
                    <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} onClick={() => goTo(l.tab)}>
                      Go to {TAB_NAME[l.tab]}
                    </button>
                  )}
                </div>
                {l.problems.length > 0 && (
                  <ul style={{ margin: '6px 0 0', paddingLeft: 18, lineHeight: 1.6, overflowWrap: 'anywhere' }} className={ui.muted}>
                    {l.problems.map((p) => <li key={p}>{p}</li>)}
                  </ul>
                )}
              </div>
            </li>
          ))}
        </ul>

        <div className={ui.stackSm} style={{ marginTop: 14 }}>
          <p className={ui.h3} style={{ margin: 0 }}>Also check by hand</p>
          <ul style={{ margin: 0, paddingLeft: 18, lineHeight: 1.6 }} className={ui.muted}>
            {view.forms_listed.flatMap((f) => f.to_add.map((t) => (
              <li key={`${f.form} ${t}`} style={{ color: 'var(--ink)' }}>{f.form}, {t}</li>
            )))}
            {view.forms_listed.filter((f) => f.left_blank > 0).map((f) => (
              <li key={f.form}>
                {f.form}: {f.left_blank} optional question{f.left_blank === 1 ? '' : 's'} left blank (no source had a value).
              </li>
            ))}
            {view.not_compared.length > 0 && (
              <li>Not compared (fewer than two sources): {view.not_compared.join(', ')}.</li>
            )}
            <li>Legal judgment, such as whether the evidence is strong enough, is yours.</li>
          </ul>
          {view.forms_listed.map((f) => <BoxesLeft key={f.form} form={f.form} parts={f.left_to_fill} />)}
        </div>
      </section>

      <section className={ui.card} aria-labelledby="approve-heading">
        <h2 id="approve-heading" className={ui.h2} style={{ marginBottom: 12 }}>Approval for filing</h2>

        {ap?.valid ? (
          <div className={ui.stackSm}>
            <p className={ui.notice} style={{ margin: 0 }}>
              ✓ Approved for filing by {ap.by} on {formatDate(ap.at)}. Ready to file.
            </p>
            {ap.note && <p style={{ margin: 0 }}><strong>Lawyer&rsquo;s note:</strong> {ap.note}</p>}
            <div className={ui.row}>
              {forms.map((f) => (
                <button key={f.id} type="button" className={`${ui.btn} ${ui.primary}`} disabled={busy !== null}
                        onClick={() => download(f.id, f.name)}>
                  {busy === 'pdf' ? 'Preparing PDF…' : `Download ${f.name}`}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className={ui.stackSm}>
            {ap?.approved && (
              <div className={ui.warning}>
                <p style={{ margin: 0 }}>
                  Approved by {ap.by} on {formatDate(ap.at)}, but the package changed since. Check it and approve again.
                  PDFs made now are marked as not approved.
                </p>
                <div className={ui.row} style={{ marginTop: 10 }}>
                  {forms.map((f) => (
                    <button key={f.id} type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} disabled={busy !== null}
                            onClick={() => download(f.id, f.name, 'approved')}>
                      {f.name} as approved
                    </button>
                  ))}
                </div>
              </div>
            )}
            {ap?.decision === 'returned' && (
              <p className={ui.muted} style={{ margin: 0 }}>
                Approval withdrawn by {ap.by} on {formatDate(ap.at)}: {ap.note}
              </p>
            )}
            {!view.ready && (
              <p className={ui.info} style={{ margin: 0 }}>
                {open} item{open === 1 ? '' : 's'} above must be done before the case can be approved.
              </p>
            )}
            {view.is_lawyer ? (
              <>
                <label style={{ display: 'flex', gap: 10, alignItems: 'flex-start',
                                cursor: view.can_approve ? 'pointer' : 'default', color: view.can_approve ? undefined : 'var(--muted)' }}>
                  <input type="checkbox" checked={tick && view.can_approve} disabled={!view.can_approve}
                         onChange={(e) => setTick(e.target.checked)} style={{ marginTop: 3 }} />
                  <span>I reviewed the whole package: the forms, the documents and the details, and it is ready to file.</span>
                </label>
                <label className={ui.field}>
                  <span className={ui.label}>Note (optional)</span>
                  <textarea className={ui.textarea} value={note} maxLength={2000} onChange={(e) => setNote(e.target.value)}
                            disabled={!view.can_approve} placeholder="For example: signed by the petitioner on Dec 2." />
                </label>
                <div>
                  <button type="button" className={`${ui.btn} ${ui.good}`} disabled={busy !== null || !view.can_approve || !tick}
                          onClick={() => act('approve', `/api/v2/cases/${caseId}/gates/final_filing`,
                                             { package_hash: view.package_hash, confirmed: true, note: note || null })}>
                    {busy === 'approve' ? 'Approving…' : 'Approve for filing'}
                  </button>
                </div>
              </>
            ) : (
              <p className={ui.info} style={{ margin: 0 }}>An attorney or admin approves the case for filing.</p>
            )}
          </div>
        )}

        {view.can_withdraw && (
          <div style={{ marginTop: 14 }}>
            {!withdrawing ? (
              <button type="button" className={`${ui.btn} ${ui.danger} ${ui.sm}`} onClick={() => setWithdrawing(true)}>
                Withdraw approval
              </button>
            ) : (
              <div className={ui.stackSm}>
                <label className={ui.field}>
                  <span className={ui.label}>Why do you withdraw it?</span>
                  <textarea className={ui.textarea} value={reason} maxLength={2000} onChange={(e) => setReason(e.target.value)}
                            placeholder="For example: the client sent a newer passport." />
                </label>
                <div className={ui.row}>
                  <button type="button" className={`${ui.btn} ${ui.danger} ${ui.sm}`} disabled={busy !== null || !reason.trim()}
                          onClick={() => act('withdraw', `/api/v2/cases/${caseId}/gates/final_filing/withdraw`, { note: reason })}>
                    {busy === 'withdraw' ? 'Withdrawing…' : 'Withdraw approval'}
                  </button>
                  <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} onClick={() => { setWithdrawing(false); setReason(''); }}>
                    Cancel
                  </button>
                </div>
              </div>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
