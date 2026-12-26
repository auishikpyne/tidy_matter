'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { apiJson, ReviewState, RuleView } from '@/lib/api';
import { Badge, formatDate } from '@/components/ui/status';
import PassageText from '@/components/legal/PassageText';
import ui from '@/components/ui/ui.module.css';

interface RulesResponse { rules: RuleView[]; can_review: boolean; problems: string[] }

const STATE: Record<ReviewState, ['ok' | 'warn' | 'bad' | 'neutral', string]> = {
  approved: ['ok', 'Approved'],
  needs_change: ['bad', 'Needs change'],
  review_again: ['warn', 'Changed: review again'],
  not_reviewed: ['neutral', 'Not reviewed'],
};

// The rulebook, one rule at a time beside the exact official text it relies on.
// An attorney or admin approves each rule; the approval is tied to the rule's exact
// wording, quotes, source text and code, so any change asks for a new review.
export default function RulesPage() {
  const [data, setData] = useState<RulesResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiJson<RulesResponse>('/api/v2/legal/rules').then(setData).catch((e: Error) => setError(e.message));
  }, []);

  if (!data) return <div className={ui.page}><p className={error ? ui.error : ui.muted}>{error ?? 'Loading rules…'}</p></div>;
  const approved = data.rules.filter((r) => r.state === 'approved').length;

  return (
    <div className={ui.page}>
      <div className={ui.pageHeader}>
        <div>
          <p className={ui.eyebrow}>Rulebook · F2A</p>
          <h1 className={ui.h1}>Rule review</h1>
        </div>
        <Badge tone={approved === data.rules.length ? 'ok' : 'warn'}>{approved} of {data.rules.length} approved</Badge>
      </div>

      {data.problems.length > 0 && (
        <p className={ui.error} role="alert" style={{ marginBottom: 16 }}>
          The rulebook does not match the source library, so no rule can be approved: {data.problems.join('; ')}
        </p>
      )}
      {!data.can_review && <p className={ui.info} style={{ marginBottom: 16 }}>You can read the rules. An attorney or admin reviews them.</p>}

      <div className={ui.stack}>
        {data.rules.map((r) => <RuleCard key={r.id} rule={r} canReview={data.can_review && data.problems.length === 0} onSaved={setData} />)}
      </div>
      <p className={ui.hint} style={{ marginTop: 20 }}>All passages come from the <Link href="/firm/sources">source library</Link>.</p>
    </div>
  );
}

function RuleCard({ rule, canReview, onSaved }: { rule: RuleView; canReview: boolean; onSaved: (d: RulesResponse) => void }) {
  const [mode, setMode] = useState<'idle' | 'change'>('idle');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tone, label] = STATE[rule.state];
  const cites = Array.from(new Set(rule.sources.map((s) => s.citation)));

  const save = async (decision: 'approved' | 'needs_change') => {
    setBusy(true);
    setError(null);
    try {
      onSaved(await apiJson<RulesResponse>(`/api/v2/legal/rules/${rule.id}/reviews`, {
        method: 'POST', body: JSON.stringify({ fingerprint: rule.fingerprint, decision, note: note || null }),
      }));
      setMode('idle');
      setNote('');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not save the review.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className={ui.card} aria-labelledby={`rule-${rule.id}`}>
      <div className={ui.cardHeader}>
        <h2 id={`rule-${rule.id}`} className={ui.h2}>{rule.title}</h2>
        <div className={ui.row}>
          {!rule.key && <Badge tone="neutral">Points to check only</Badge>}
          <Badge tone={tone}>{label}</Badge>
        </div>
      </div>
      <div className={ui.grid2}>
        <div className={ui.stackSm}>
          <p className={ui.label} style={{ margin: 0 }}>What the rule says</p>
          <p style={{ margin: 0, lineHeight: 1.6 }}>{rule.plain}</p>
          <p className={ui.label} style={{ margin: '8px 0 0' }}>Answers it uses</p>
          <ul style={{ margin: 0, paddingLeft: 20 }} className={ui.muted}>
            {rule.facts.map((f) => <li key={f.field}>{f.label}</li>)}
          </ul>
          {rule.last && (
            <p className={ui.hint} style={{ margin: '8px 0 0' }}>
              Last review: {rule.last.decision === 'approved' ? 'approved' : 'needs change'} by {rule.last.reviewed_by ?? 'a lawyer'} on{' '}
              {formatDate(rule.last.reviewed_at)}{rule.last.note ? `: "${rule.last.note}"` : ''}.
              {rule.state === 'review_again' && ' The rule or its source text changed since then.'}
            </p>
          )}
          {error && <p className={ui.error} role="alert">{error}</p>}
          {canReview && rule.state !== 'approved' && mode === 'idle' && (
            <div className={ui.row} style={{ marginTop: 8 }}>
              <button type="button" className={`${ui.btn} ${ui.good} ${ui.sm}`} disabled={busy} onClick={() => save('approved')}>
                {busy ? 'Saving…' : 'Approve rule'}
              </button>
              <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} disabled={busy} onClick={() => setMode('change')}>
                Needs change
              </button>
            </div>
          )}
          {canReview && mode === 'change' && (
            <div className={ui.stackSm} style={{ marginTop: 8 }}>
              <label className={ui.field}>
                <span className={ui.label}>What needs to change?</span>
                <textarea className={ui.textarea} value={note} maxLength={2000} onChange={(e) => setNote(e.target.value)} />
              </label>
              <div className={ui.row}>
                <button type="button" className={`${ui.btn} ${ui.primary} ${ui.sm}`} disabled={busy || !note.trim()} onClick={() => save('needs_change')}>
                  {busy ? 'Saving…' : 'Save'}
                </button>
                <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} disabled={busy} onClick={() => setMode('idle')}>Cancel</button>
              </div>
            </div>
          )}
        </div>
        <div className={ui.stackSm}>
          <p className={ui.label} style={{ margin: 0 }}>Exact source text (quoted words highlighted)</p>
          {cites.map((c) => {
            const src = rule.sources.filter((s) => s.citation === c);
            return <PassageText key={c} passage={src[0].passage} quotes={src.map((s) => s.quote)} compact />;
          })}
        </div>
      </div>
    </section>
  );
}
