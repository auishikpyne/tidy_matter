'use client';

import { use, useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { apiJson, CaseDetail } from '@/lib/api';
import { caseTypeName } from '@/lib/caseTypes';
import { Badge, formatDate, TURN } from '@/components/ui/status';
import PeopleCard from '@/components/case/PeopleCard';
import DocumentListEditor from '@/components/case/DocumentListEditor';
import DocumentReview from '@/components/case/DocumentReview';
import CrossMatchPanel from '@/components/case/CrossMatchPanel';
import IntakeAnswers from '@/components/case/IntakeAnswers';
import StrategyPanel from '@/components/case/StrategyPanel';
import CaseMessages from '@/components/case/CaseMessages';
import FormsPanel from '@/components/case/FormsPanel';
import FilingPanel from '@/components/case/FilingPanel';
import { useLiveMessages } from '@/components/messages/MessageThread';
import ui from '@/components/ui/ui.module.css';

type TabId = 'people' | 'interview' | 'strategy' | 'documents' | 'forms' | 'filing' | 'messages';
const TABS: { id: TabId; label: string }[] = [
  { id: 'people', label: 'People' },
  { id: 'interview', label: 'Interview answers' },
  { id: 'strategy', label: 'Strategy' },
  { id: 'documents', label: 'Documents' },
  { id: 'forms', label: 'Forms' },
  { id: 'filing', label: 'Filing' },
  { id: 'messages', label: 'Messages' },
];

/** Open the case where the work is: the tab of the workflow controller's next action. */
function firstTab(d: CaseDetail): TabId {
  return d.workflow?.next.tab ?? 'people';
}

/** Where the case is (step n of 8, as a thin bar) and the one next action, with a button to its tab. */
function NextStep({ flow, onGo, tab }: { flow: CaseDetail['workflow']; onGo: (tab: TabId) => void; tab: TabId }) {
  const at = flow.steps.findIndex((s) => s.state === 'current');
  const ready = flow.step === 'ready_to_file';
  return (
    <section className={`${ui.nextStep} ${ready ? ui.nextStepReady : ''}`} aria-label="Next step">
      <div className={ui.nextStepHead}>
        <div style={{ minWidth: 0 }}>
          <p className={ui.nextStepCount}>Step {at + 1} of {flow.steps.length}</p>
          <h2 className={ui.nextStepTitle}>{flow.label}</h2>
        </div>
        {/* No button when the work is on the tab already open. */}
        {flow.next.tab !== tab && (
          <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} onClick={() => onGo(flow.next.tab)}>
            Go to {TABS.find((t) => t.id === flow.next.tab)?.label}
          </button>
        )}
      </div>
      <div className={ui.progress} aria-hidden>
        {flow.steps.map((s) => (
          <span key={s.id} title={s.label} className={s.state === 'todo' ? ui.progressTodo : ui.progressDone} />
        ))}
      </div>
      <p className={ui.nextStepText}><strong>{TURN[flow.next.who]}:</strong> {flow.next.text}</p>
    </section>
  );
}

/** A short status beside each tab name, so staff see what needs doing without opening it. */
function tabStatus(id: TabId, d: CaseDetail): ['neutral' | 'info' | 'ok' | 'warn' | 'bad', string] | null {
  if (id === 'interview') {
    if (!d.intake.complete) return null;
    return d.intake.to_check > 0 ? ['warn', `${d.intake.to_check} to check`] : ['ok', 'Checked'];
  }
  if (id === 'strategy') {
    if (d.strategy.confirmed) return d.strategy.stale ? ['warn', 'Out of date'] : ['ok', 'Confirmed'];
    if (d.strategy.latest_id) {
      if (d.strategy.stale) return ['warn', 'Out of date'];
      if (d.strategy.rejected) return ['bad', 'Rejected'];
      if (d.strategy.path === 'not_eligible') return ['bad', 'Not eligible'];
      if (d.strategy.path === 'need_more_info') return ['warn', 'Answers missing'];
      return ['info', 'To review'];
    }
    return null;
  }
  // A workflow step that is done gives its tab a tick.
  const stepDone = (step: string) => d.workflow?.steps.find((s) => s.id === step)?.state === 'done';
  if (id === 'documents') {
    if (!d.document_list_approved) return null;
    if (stepDone('document_review')) return ['ok', 'Done'];
    const toReview = d.documents.filter((x) => x.review_status === 'pending').length;
    return toReview ? ['info', `${toReview} to review`] : null;
  }
  if (id === 'forms') return stepDone('form_prep') ? ['ok', 'Done'] : null;
  if (id === 'filing') {
    if (d.filing?.valid) return ['ok', 'Ready to file'];
    if (d.filing?.approved) return ['warn', 'Approve again'];
    return null;
  }
  if (id === 'messages') {
    const unread = d.people.reduce((n, p) => n + p.unread_messages, 0);
    return unread ? ['bad', `${unread} new`] : null;
  }
  return null;
}

// One case, from the database, in tabs in the order the work is done:
// people and invitations, the client's interview answers, the strategy (gate 1),
// then documents (build and send the list, then review what the client uploads), the forms, the final review
// and approval for filing (gate 3), and messages.
export default function CasePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [detail, setDetail] = useState<CaseDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<TabId | null>(null);
  const tabRefs = useRef<Record<TabId, HTMLButtonElement | null>>({ people: null, interview: null, strategy: null, documents: null, forms: null, filing: null, messages: null });

  const load = useCallback(() => {
    apiJson<CaseDetail>(`/api/v2/cases/${id}`)
      .then((d) => {
        setDetail(d);
        setError(null);
        // First load only: the tab in the link (#documents), or where the work is.
        setTab((current) => {
          if (current) return current;
          const fromLink = window.location.hash.slice(1) as TabId;
          return TABS.some((t) => t.id === fromLink) ? fromLink : firstTab(d);
        });
      })
      .catch((e: Error) => setError(e.message));
  }, [id]);

  useEffect(() => { load(); }, [load]);
  // A client's new message updates the Messages tab at once.
  useLiveMessages(`case_id=eq.${id}`, load);

  const choose = (id: TabId) => {
    setTab(id);
    window.history.replaceState(null, '', `#${id}`);  // a refresh or shared link opens the same tab
  };
  const onTabKey = (e: React.KeyboardEvent, i: number) => {
    const step = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0;
    if (!step) return;
    const next = TABS[(i + step + TABS.length) % TABS.length].id;
    choose(next);
    tabRefs.current[next]?.focus();
  };

  if (error && !detail) {
    return (
      <div className={ui.page}>
        <p className={ui.error} role="alert">{error}</p>
        <p><Link href="/firm/dashboard">Back to cases</Link></p>
      </div>
    );
  }
  if (!detail || !tab) return <div className={ui.page}><p className={ui.muted}>Loading case…</p></div>;

  return (
    <div className={ui.page}>
      <div className={ui.pageHeader}>
        <div>
          <p className={ui.eyebrow}><Link href="/firm/dashboard" style={{ color: 'inherit' }}>&larr; Cases</Link></p>
          <h1 className={ui.h1}>{detail.case.title}</h1>
          <div className={ui.row} style={{ marginTop: 10 }}>
            <span className={ui.muted}>
              {/* The category is the lawyer's decision: shown only once they accept the strategy. */}
              {detail.strategy.confirmed && `${caseTypeName(detail.case.case_type)} · `}opened {formatDate(detail.case.created_at)}
            </span>
          </div>
        </div>
        <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} onClick={load}>Refresh</button>
      </div>

      {error && <p className={ui.error} role="alert" style={{ marginBottom: 12 }}>{error}</p>}

      {detail.workflow && <NextStep flow={detail.workflow} onGo={choose} tab={tab} />}

      <div className={ui.tabs} role="tablist" aria-label="Case sections">
        {TABS.map((t, i) => {
          const status = tabStatus(t.id, detail);
          const active = tab === t.id;
          return (
            <button key={t.id} type="button" role="tab" id={`tab-${t.id}`} aria-selected={active}
                    aria-controls={`panel-${t.id}`} tabIndex={active ? 0 : -1}
                    ref={(el) => { tabRefs.current[t.id] = el; }}
                    className={`${ui.tab} ${active ? ui.tabActive : ''}`}
                    onClick={() => choose(t.id)} onKeyDown={(e) => onTabKey(e, i)}>
              {status?.[0] === 'ok' ? (
                <><span className={`${ui.tabNum} ${ui.tabDone}`} aria-hidden>✓</span>{t.label}<span className={ui.srOnly}> ({status[1]})</span></>
              ) : (
                <><span className={ui.tabNum} aria-hidden>{i + 1}</span>{t.label}{status && <Badge tone={status[0]}>{status[1]}</Badge>}</>
              )}
            </button>
          );
        })}
      </div>

      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
        {tab === 'people' && <PeopleCard detail={detail} onChange={setDetail} />}
        {tab === 'interview' && <IntakeAnswers caseId={detail.case.id} onReviewed={load} />}
        {tab === 'strategy' && <StrategyPanel detail={detail} onCaseChange={load} goTo={choose} />}
        {tab === 'documents' && (detail.document_list_approved
          ? <div className={ui.stack}><CrossMatchPanel detail={detail} /><DocumentReview detail={detail} onChange={setDetail} /></div>
          : <DocumentListEditor detail={detail} onChange={setDetail} goToStrategy={() => choose('strategy')} />)}
        {tab === 'forms' && <FormsPanel detail={detail} goToStrategy={() => choose('strategy')} onChange={load} />}
        {tab === 'filing' && <FilingPanel caseId={detail.case.id} goTo={choose} onChange={load} />}
        {tab === 'messages' && <CaseMessages detail={detail} onRead={load} />}
      </div>
    </div>
  );
}
