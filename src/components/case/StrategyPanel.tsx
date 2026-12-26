'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { apiJson, CaseDetail, LegalBasis, Outcome, RuleResult, StrategySnapshot, StrategyView } from '@/lib/api';
import { Badge, formatDate } from '@/components/ui/status';
import PassageText from '@/components/legal/PassageText';
import ui from '@/components/ui/ui.module.css';

const OUTCOME_TONE: Record<Outcome, 'ok' | 'bad' | 'neutral' | 'warn'> = {
  met: 'ok', not_met: 'bad', does_not_apply: 'neutral', review: 'warn', unknown: 'warn',
};
// Shown first: the results the lawyer has to act on. "Met" and "Does not apply" are folded away.
const ATTENTION: Outcome[] = ['not_met', 'review', 'unknown'];

const box = { border: '1px solid var(--line)', borderRadius: 10, padding: '12px 14px' } as const;

/**
 * Gate 1. Code applies the reviewed rules to the client's answers (checked ones first) and recommends a path; every result
 * shows the facts and the exact law it is based on. The lawyer confirms before any list is sent.
 * Layout: recommendation → what needs attention → your decision. Each fact is shown once.
 * Suggested documents appear on the Documents tab, after the strategy is accepted.
 */
export default function StrategyPanel({ detail, onCaseChange, goTo }:
  { detail: CaseDetail; onCaseChange: () => void; goTo: (tab: 'interview' | 'documents') => void }) {
  const caseId = detail.case.id;
  const [view, setView] = useState<StrategyView | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(false);
  const [note, setNote] = useState('');

  const load = useCallback(() => {
    apiJson<StrategyView>(`/api/v2/cases/${caseId}/strategy`).then(setView).catch((e: Error) => setError(e.message));
  }, [caseId]);
  useEffect(() => { load(); }, [load]);

  const act = async (key: string, path: string, body?: object) => {
    setBusy(key);
    setError(null);
    try {
      setView(await apiJson<StrategyView>(path, { method: 'POST', body: body ? JSON.stringify(body) : undefined }));
      setTick(false);
      setNote('');
      onCaseChange();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'That did not work.');
    } finally {
      setBusy(null);
    }
  };

  if (!view) return <section className={ui.card}><p className={ui.muted}>{error ?? 'Loading strategy…'}</p></section>;
  const s = view.strategy;
  const prepare = () => act('prepare', `/api/v2/cases/${caseId}/strategy`);

  if (!s) {
    return (
      <section className={ui.card}>
        <h2 className={ui.h2}>Strategy</h2>
        {error && <p className={ui.error} role="alert">{error}</p>}
        <div className={ui.empty}>
          <p style={{ margin: '0 0 12px' }}>
            Recommends a path from the client&rsquo;s answers so far, with the law behind each point. You accept it, with your own changes, or reject it.
            {detail.intake.to_check > 0 && ` ${detail.intake.to_check} answer${detail.intake.to_check === 1 ? ' is' : 's are'} not checked yet; they are used and marked.`}
          </p>
          <button type="button" className={`${ui.btn} ${ui.primary}`} disabled={busy !== null} onClick={prepare}>
            {busy === 'prepare' ? 'Preparing…' : 'Prepare strategy'}
          </button>
        </div>
      </section>
    );
  }

  return (
    <div className={ui.stack}>
      <section className={ui.card} aria-labelledby="strategy-heading">
        <div className={ui.cardHeader}>
          <h2 id="strategy-heading" className={ui.h2}>Strategy</h2>
          <div className={ui.row}>
            <span className={ui.hint}>Prepared {formatDate(s.created_at)}</span>
            <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} disabled={busy !== null} onClick={prepare}>
              {busy === 'prepare' ? 'Preparing…' : 'Prepare again'}
            </button>
          </div>
        </div>
        {error && <p className={ui.error} role="alert" style={{ marginBottom: 12 }}>{error}</p>}
        <StrategyBody s={s} staleWhy={view.state.stale ? view.state.stale_why ?? 'answers' : null} />
      </section>

      <section className={ui.card} aria-labelledby="confirm-heading">
        <h2 id="confirm-heading" className={ui.h2} style={{ marginBottom: 12 }}>Your decision</h2>
        {view.state.confirmed ? (
          <div className={ui.stackSm}>
            <p className={view.state.stale ? ui.warning : ui.notice} style={{ margin: 0 }}>
              ✓ Accepted by {view.state.confirmed_by ?? 'a lawyer'} on {formatDate(view.state.confirmed_at!)}.
              {view.state.stale && ` The ${view.state.stale_why === 'rules' ? 'law rules' : 'answers'} changed since: prepare it again and decide again.`}
            </p>
            {view.state.note && <p style={{ margin: 0 }}><strong>Lawyer&rsquo;s note:</strong> {view.state.note}</p>}
            {!view.state.stale && (
              <div>
                <button type="button" className={`${ui.btn} ${ui.primary}`} onClick={() => goTo('documents')}>Next: the document list</button>
              </div>
            )}
          </div>
        ) : view.state.rejected ? (
          <div className={ui.stackSm}>
            <p className={ui.error} style={{ margin: 0 }}>
              ✕ Rejected by {view.state.decided_by ?? 'a lawyer'} on {formatDate(view.state.decided_at!)}: {view.state.note}
            </p>
          </div>
        ) : (
          <div className={ui.stackSm}>
            {view.blockers.length > 0 && (
              <div className={ui.warning} style={{ margin: 0 }}>
                <p style={{ margin: '0 0 4px', fontWeight: 600 }}>Before you can accept</p>
                <ul style={{ margin: 0, paddingLeft: 20, lineHeight: 1.6 }}>
                  {view.blockers.map((b) => (
                    <li key={b}>
                      {b}{' '}
                      {b.includes('not reviewed') && <Link href="/firm/rules">Review the rules</Link>}
                      {((b.includes('answer') && b.includes('to check')) || b.startsWith('Missing answers')) && (
                        <button type="button" className={`${ui.btn} ${ui.link} ${ui.small}`} onClick={() => goTo('interview')}>{b.startsWith('Missing') ? 'Open the interview' : 'Check the answers'}</button>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {view.is_lawyer ? (
              <>
                <label style={{ display: 'flex', gap: 10, alignItems: 'flex-start',
                                cursor: view.can_confirm ? 'pointer' : 'default', color: view.can_confirm ? undefined : 'var(--muted)' }}>
                  <input type="checkbox" checked={tick && view.can_confirm} disabled={!view.can_confirm}
                         onChange={(e) => setTick(e.target.checked)} style={{ marginTop: 3 }} />
                  <span>I have reviewed the client&rsquo;s answers and this strategy, including the sources it is based on.</span>
                </label>
                <label className={ui.field}>
                  <span className={ui.label}>Your changes or notes (optional)</span>
                  <textarea className={ui.textarea} value={note} maxLength={4000} onChange={(e) => setNote(e.target.value)}
                            placeholder="For example: agree, but get the court record of the 2019 refusal first." />
                </label>
                <div className={ui.row}>
                  <button type="button" className={`${ui.btn} ${ui.good}`} disabled={busy !== null || !view.can_confirm || !tick}
                          onClick={() => act('confirm', `/api/v2/cases/${caseId}/gates/strategy`, { strategy_id: s.id, confirmed: true, note: note || null })}>
                    {busy === 'confirm' ? 'Accepting…' : 'Accept strategy'}
                  </button>
                  <button type="button" className={`${ui.btn} ${ui.secondary}`} disabled={busy !== null || !view.can_reject || !note.trim()}
                          title={note.trim() ? undefined : 'Write why in the box above'}
                          onClick={() => act('reject', `/api/v2/cases/${caseId}/gates/strategy/reject`, { strategy_id: s.id, note })}>
                    {busy === 'reject' ? 'Rejecting…' : 'Reject'}
                  </button>
                </div>
              </>
            ) : (
              <p className={ui.info} style={{ margin: 0 }}>An attorney or admin confirms the strategy.</p>
            )}
          </div>
        )}
      </section>

      <ScopeFooter s={s} />
    </div>
  );
}

function StrategyBody({ s, staleWhy }: { s: StrategySnapshot; staleWhy: 'answers' | 'rules' | null }) {
  const [showPassed, setShowPassed] = useState(false);
  const attention = s.results.filter((r) => ATTENTION.includes(r.outcome))
    .sort((a, b) => ATTENTION.indexOf(a.outcome) - ATTENTION.indexOf(b.outcome));
  const passed = s.results.filter((r) => !ATTENTION.includes(r.outcome));
  const tone = s.path.code === 'not_eligible' ? ui.error : s.path.code === 'need_more_info' || attention.length ? ui.warning : ui.notice;
  const unchecked = s.facts.filter((f) => f.checked === false).length;

  return (
    <div className={ui.stack}>
      {staleWhy && (
        <p className={ui.warning} style={{ margin: 0 }}>
          {staleWhy === 'rules' ? 'The law rules changed' : 'Checked answers changed'} after this strategy was prepared. Prepare it again.
        </p>
      )}

      {/* 1. The result, decided by code */}
      <div className={tone} style={{ margin: 0 }}>
        <p style={{ margin: 0, fontWeight: 700, fontSize: 16 }}>{s.path.label}</p>
        <p style={{ margin: '4px 0 0' }}>{s.path.why}</p>
        {s.path.basis && s.path.basis.length > 0 && <LegalBasisList basis={s.path.basis} />}
        {unchecked > 0 && (
          <p style={{ margin: '6px 0 0', fontSize: 13, opacity: 0.85 }}>
            Based on {unchecked} answer{unchecked === 1 ? '' : 's'} you have not checked yet.
          </p>
        )}
      </div>

      {/* 2. What the lawyer has to act on: one plain line, then the rules on request */}
      <div>
        {attention.length > 0 ? (
          <>
            <h3 className={ui.h3}>Needs your attention ({attention.length})</h3>
            <ul className={ui.list}>{attention.map((r) => <RuleRow key={r.rule_id} r={r} s={s} />)}</ul>
          </>
        ) : (
          <p style={{ margin: 0 }}>
            <strong>All {s.results.length} rules checked.</strong> <span className={ui.muted}>Nothing needs your attention.</span>
          </p>
        )}
        {passed.length > 0 && (
          <>
            <button type="button" className={`${ui.btn} ${ui.link} ${ui.small}`} aria-expanded={showPassed}
                    onClick={() => setShowPassed(!showPassed)} style={{ marginTop: 4, paddingLeft: 0 }}>
              {showPassed ? 'Hide' : 'Show'} {attention.length > 0 ? `the other ${passed.length}` : `the ${passed.length}`} rule{passed.length === 1 ? '' : 's'}
            </button>
            {showPassed && <ul className={ui.list}>{passed.map((r) => <RuleRow key={r.rule_id} r={r} s={s} />)}</ul>}
          </>
        )}
      </div>

      <Summary s={s} />

    </div>
  );
}

// The law the recommendation rests on: the top 3 with what each says and its exact words,
// each linked to the official text. The rest stay one click away.
function LegalBasisList({ basis }: { basis: LegalBasis[] }) {
  const [all, setAll] = useState(false);
  // Laws that support the same point (a statute and its regulation) sit under one line.
  const groups: { why: string; laws: LegalBasis[] }[] = [];
  for (const b of basis) {
    const g = groups.find((x) => x.why === b.why);
    if (g) g.laws.push(b); else groups.push({ why: b.why, laws: [b] });
  }
  const shown = all ? groups : groups.slice(0, 3);
  return (
    <div style={{ marginTop: 10, color: 'var(--ink)' }}>
      <p style={{ margin: '0 0 6px', fontSize: 13, fontWeight: 600 }}>Based on this law</p>
      <ol style={{ margin: 0, paddingLeft: 20, display: 'flex', flexDirection: 'column', gap: 10 }}>
        {shown.map((g) => (
          <li key={g.why} style={{ fontSize: 14, lineHeight: 1.5 }}>
            <span>{g.why}</span>
            {g.laws.map((b) => (
              <span key={b.citation} style={{ display: 'block', marginTop: 2 }}>
                <a href={b.read_url} target="_blank" rel="noopener noreferrer" style={{ fontWeight: 600 }}>
                  {b.citation} ↗
                </a>
                {b.ina && <span className={ui.hint}> · {b.ina}</span>}
                <span className={ui.hint} style={{ display: 'block', fontStyle: 'italic' }}>&ldquo;{b.quote}&rdquo;</span>
                {b.footnotes?.map((n) => (
                  <span key={n} className={`${ui.hint} ${ui.small}`} style={{ display: 'block' }}>Official note: {n}</span>
                ))}
              </span>
            ))}
          </li>
        ))}
      </ol>
      {groups.length > 3 && (
        <button type="button" className={`${ui.btn} ${ui.link} ${ui.small}`} onClick={() => setAll(!all)}
                style={{ padding: 0, marginTop: 6 }}>
          {all ? 'Show fewer' : `Show all ${groups.length}`}
        </button>
      )}
    </div>
  );
}

// The rule results in a few lines, written by code. Older strategies carry an AI-written summary, which is no longer shown.
function Summary({ s }: { s: StrategySnapshot }) {
  const [open, setOpen] = useState(false);
  if (s.summary.written_by !== 'code' || s.summary.kept.length === 0) return null;
  return (
    <div style={box}>
      <button type="button" className={`${ui.btn} ${ui.link} ${ui.small}`} aria-expanded={open}
              onClick={() => setOpen(!open)} style={{ padding: 0, fontWeight: 600 }}>
        {open ? '▾' : '▸'} Summary in plain words
      </button>
      {open && (
        <ul style={{ margin: '8px 0 0', paddingLeft: 20, lineHeight: 1.6 }}>
          {s.summary.kept.map((x) => <li key={x.text}>{x.text}</li>)}
        </ul>
      )}
    </div>
  );
}

function RuleRow({ r, s }: { r: RuleResult; s: StrategySnapshot }) {
  const [open, setOpen] = useState(false);
  const facts = s.facts.filter((f) => r.facts_used.includes(f.field));
  const byCitation = Object.fromEntries(s.passages.map((p) => [p.citation, p]));
  const cites = Array.from(new Set(r.sources.map((x) => x.citation)));

  return (
    <li className={ui.listItem} style={{ padding: '12px 0' }}>
      {/* Title and badge share a line; on a phone the badge drops under the title. */}
      <div className={ui.spread} style={{ alignItems: 'flex-start', gap: '4px 12px' }}>
        <p style={{ margin: 0, fontWeight: 600, flex: '1 1 220px', minWidth: 0 }}>{r.title}</p>
        <Badge tone={OUTCOME_TONE[r.outcome]}>{r.label}</Badge>
      </div>
      <div>
        <div>
          <p className={ui.muted} style={{ margin: '2px 0 0' }}>{r.reason}</p>
          {r.unchecked_labels && r.unchecked_labels.length > 0 && (
            <p className={ui.hint} style={{ margin: '2px 0 0', color: 'var(--warn)' }}>
              Uses the client&rsquo;s answer, not checked yet: {r.unchecked_labels.join(', ')}
            </p>
          )}
          {r.disagree_labels.length > 0 && (
            <p className={ui.warning} style={{ margin: '6px 0 0' }}>Checked answers disagree: {r.disagree_labels.join(', ')}. Neither is used.</p>
          )}
          <button type="button" className={`${ui.btn} ${ui.link} ${ui.small}`} aria-expanded={open}
                  onClick={() => setOpen(!open)} style={{ padding: 0, marginTop: 4 }}>
            {open ? 'Hide' : 'Based on'}
          </button>
        </div>
      </div>
      {open && (
        <div className={ui.stackSm} style={{ ...box, marginTop: 8, background: 'var(--paper)' }}>
          <p className={ui.muted} style={{ margin: 0 }}><strong>The rule:</strong> {r.plain}</p>
          <div>
            <p className={ui.label} style={{ margin: '0 0 4px' }}>Answers used</p>
            {facts.length === 0 ? <p className={ui.muted} style={{ margin: 0 }}>None of its answers are checked yet.</p> : (
              <ul style={{ margin: 0, paddingLeft: 20 }} className={ui.muted}>
                {facts.map((f) => (
                  <li key={f.id}>{f.label}: <strong style={{ color: 'var(--ink)' }}>{f.display}</strong>
                    {f.client_words && <> (client: &ldquo;{f.client_words}&rdquo;)</>}
                    {f.checked === false ? <> · <span style={{ color: 'var(--warn)' }}>not checked yet</span></>
                      : f.verified_by && <> · checked by {f.verified_by}</>}</li>
                ))}
              </ul>
            )}
          </div>
          <p className={ui.label} style={{ margin: 0 }}>Law</p>
          {cites.map((c) => byCitation[c] && (
            <PassageText key={c} passage={byCitation[c]} compact
                         quotes={r.sources.filter((x) => x.citation === c).map((x) => x.quote)} />
          ))}
        </div>
      )}
    </li>
  );
}

// Scope statement and the law versions: always available, never in the way.
function ScopeFooter({ s }: { s: StrategySnapshot }) {
  const [open, setOpen] = useState(false);
  return (
    <div className={ui.hint} style={{ padding: '0 4px' }}>
      <button type="button" className={`${ui.btn} ${ui.link} ${ui.small}`} aria-expanded={open}
              onClick={() => setOpen(!open)} style={{ padding: 0 }}>
        {open ? '▾' : '▸'} What these rules do not check ({s.not_checked.length})
      </button>
      {open && (
        <ul style={{ margin: '6px 0 8px', paddingLeft: 20, lineHeight: 1.6 }}>
          {s.not_checked.map((n) => (
            <li key={n.text}>{n.text}{n.citations.length > 0 && <> ({n.citations.join('; ')})</>}</li>
          ))}
        </ul>
      )}
      <p style={{ margin: '6px 0 0' }}>
        Law used: {Array.from(new Set(s.sources.map((src) => src.title.split(',')[0]))).join(' · ')}.{' '}
        <Link href="/firm/sources">See sources and versions</Link>
      </p>
    </div>
  );
}
