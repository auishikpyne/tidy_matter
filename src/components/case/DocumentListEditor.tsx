'use client';

import { useEffect, useState } from 'react';
import { apiJson, CaseDetail, DocumentRecommendation, RecommendedDocument } from '@/lib/api';
import { roleTitle, sortPeople } from '@/lib/caseTypes';
import { Badge, formatDate } from '@/components/ui/status';
import AddItemForm from './AddItemForm';
import ui from '@/components/ui/ui.module.css';

/**
 * Before gate 2: once the lawyer accepts the strategy (gate 1), the documents it calls for are
 * recommended here, each with the law that asks for it. The lawyer adds them, removes what does
 * not fit, adds their own, then sends the list. Clients see nothing until then.
 */
export default function DocumentListEditor({ detail, onChange, goToStrategy }:
  { detail: CaseDetail; onChange: (d: CaseDetail) => void; goToStrategy: () => void }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const run = async (key: string, path: string, init: RequestInit) => {
    setBusy(key);
    setError(null);
    try {
      onChange(await apiJson<CaseDetail>(path, init));
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : 'That did not work.');
      return false;
    } finally {
      setBusy(null);
    }
  };

  const caseId = detail.case.id;
  const lastReturn = detail.gates.find((g) => g.gate === 'document_list' && g.decision === 'returned');
  const count = detail.checklist.length;
  const strategyReady = detail.strategy.confirmed && !detail.strategy.stale;

  // The recommendation is decided by code from the accepted strategy; nothing is added by itself.
  const [rec, setRec] = useState<DocumentRecommendation | null>(null);
  useEffect(() => {
    if (!strategyReady) return;
    apiJson<DocumentRecommendation>(`/api/v2/cases/${caseId}/documents/recommended`)
      .then(setRec)
      .catch((e: Error) => setError(e.message));
  }, [caseId, strategyReady]);

  const onList = (d: RecommendedDocument) => detail.checklist.some((i) =>
    i.name.toLowerCase() === d.name.toLowerCase() && detail.people.find((p) => p.id === i.person_id)?.role === d.role);
  const toAdd = strategyReady && rec ? rec.documents.filter((d) => !onList(d)) : [];
  const addRecommended = (ids?: string[]) =>
    run(ids ? `add-${ids[0]}` : 'add-all', `/api/v2/cases/${caseId}/checklist/recommended`,
        { method: 'POST', body: JSON.stringify(ids ? { ids } : {}) });

  return (
    <section className={ui.card} aria-labelledby="doclist-heading">
      <div className={ui.cardHeader}>
        <div>
          <h2 id="doclist-heading" className={ui.h2}>Document list</h2>
        </div>
        <Badge tone="warn">Not sent yet</Badge>
      </div>

      {error && <p className={ui.error} role="alert" style={{ marginBottom: 12 }}>{error}</p>}
      {lastReturn && (
        <p className={ui.warning} style={{ marginBottom: 12 }}>
          Sent back by {lastReturn.decided_by ?? 'a colleague'} on {formatDate(lastReturn.decided_at)}: {lastReturn.note}
        </p>
      )}

      {!strategyReady && (
        <div className={ui.info} style={{ marginBottom: 16 }}>
          {detail.strategy.confirmed
            ? 'The answers changed after the strategy was accepted. Prepare it again and accept it; '
            : 'Accept the strategy first. '}
          The documents it calls for then appear here, each with the law that asks for it.{' '}
          <button type="button" className={`${ui.btn} ${ui.link} ${ui.small}`} onClick={goToStrategy}>Open the Strategy tab</button>
        </div>
      )}

      {toAdd.length > 0 && (
        <section aria-labelledby="rec-heading" style={{ border: '1px solid var(--line)', borderRadius: 10, padding: 16, marginBottom: 20 }}>
          <div className={ui.spread} style={{ marginBottom: 4 }}>
            <div>
              <h3 id="rec-heading" className={ui.h3}>Recommended for this case</h3>
            </div>
            <button type="button" className={`${ui.btn} ${ui.primary} ${ui.sm}`} disabled={busy !== null} onClick={() => addRecommended()}>
              {busy === 'add-all' ? 'Adding…' : `Add all ${toAdd.length}`}
            </button>
          </div>
          <ul className={ui.list}>
            {toAdd.map((d) => (
              <li key={d.id} className={ui.listItem}>
                <div className={ui.spread} style={{ alignItems: 'flex-start', flexWrap: 'nowrap' }}>
                  <div style={{ minWidth: 0, flex: 1 }}>
                    <div className={ui.row} style={{ gap: 8 }}>
                      <span style={{ fontWeight: 600 }}>{d.name}</span>
                      <Badge tone={d.need === 'needed' ? 'info' : 'neutral'}>{d.need === 'needed' ? 'Needed' : 'If applicable'}</Badge>
                    </div>
                    <p className={ui.muted} style={{ margin: '2px 0 0' }}>{roleTitle(d.role)} · {d.why}</p>
                    <SourceLine citation={d.citation} quote={d.quote} url={d.read_url} />
                  </div>
                  <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} disabled={busy !== null}
                          onClick={() => addRecommended([d.id])}>
                    {busy === `add-${d.id}` ? 'Adding…' : 'Add'}
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      {sortPeople(detail.people).map((person) => {
        const items = detail.checklist.filter((i) => i.person_id === person.id);
        if (items.length === 0) return null;
        return (
          <div key={person.id} style={{ marginBottom: 18 }}>
            <h3 className={ui.h3} style={{ marginBottom: 4 }}>{person.full_name}</h3>
            <p className={ui.hint} style={{ margin: 0 }}>{roleTitle(person.role)}</p>
            <ul className={ui.list}>
              {items.map((item) => (
                <li key={item.id} className={ui.listItem}>
                  <div className={ui.spread}>
                    <div style={{ minWidth: 0, flex: '1 1 260px' }}>
                      <div className={ui.row} style={{ gap: 8 }}>
                        <span style={{ fontWeight: 600 }}>{item.name}</span>
                        <Badge tone={item.required ? 'info' : 'neutral'}>{item.required ? 'Required' : 'If applicable'}</Badge>
                      </div>
                      {item.instructions && <p className={ui.muted} style={{ margin: '4px 0 0' }}>{item.instructions}</p>}
                      {item.source_citation && <SourceLine citation={item.source_citation} url={item.source_url ?? null} />}
                    </div>
                    <div className={ui.row}>
                      <button type="button" className={`${ui.btn} ${ui.link} ${ui.small}`} disabled={busy !== null}
                              onClick={() => run(`req-${item.id}`, `/api/v2/checklist/${item.id}`, { method: 'PATCH', body: JSON.stringify({ required: !item.required }) })}>
                        Mark {item.required ? 'optional' : 'required'}
                      </button>
                      <button type="button" className={`${ui.btn} ${ui.danger} ${ui.sm}`} disabled={busy !== null}
                              onClick={() => run(`rm-${item.id}`, `/api/v2/checklist/${item.id}`, { method: 'PATCH', body: JSON.stringify({ removed: true }) })}>
                        Remove
                      </button>
                    </div>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        );
      })}

      {strategyReady && rec && rec.notes.length > 0 && (
        <div className={ui.stackSm} style={{ marginBottom: 16 }}>
          {rec.notes.map((n) => (
            <p key={n.text} className={ui.hint} style={{ margin: 0 }}>
              {n.text} <SourceLine citation={n.citation} url={n.read_url} inline />
            </p>
          ))}
        </div>
      )}

      {(strategyReady || count > 0) && <AddItemForm detail={detail} onChange={onChange} />}

      <hr className={ui.divider} />

      <div className={ui.spread}>
        <p className={ui.muted} style={{ margin: 0 }}>
          {count === 0 ? 'Add documents before sending.' : `${count} document${count === 1 ? '' : 's'} on the list`}
        </p>
        <button type="button" className={`${ui.btn} ${ui.good}`} disabled={busy !== null || !strategyReady || count === 0}
                onClick={() => run('approve', `/api/v2/cases/${caseId}/gates/document_list`,
                                   { method: 'POST', body: JSON.stringify({ decision: 'approved' }) })}>
          {busy === 'approve' ? 'Sending…' : 'Send list to client'}
        </button>
      </div>
    </section>
  );
}

/** Where a document comes from: the exact words of the law with its official link, or the firm's own list. */
function SourceLine({ citation, quote, url, inline }:
  { citation: string | null; quote?: string | null; url: string | null; inline?: boolean }) {
  const link = citation && url
    ? <a href={url} target="_blank" rel="noopener noreferrer">{citation} ↗</a>
    : citation;
  if (inline) return <>({link})</>;
  return (
    <p className={ui.hint} style={{ margin: '4px 0 0' }}>
      {citation
        ? <>{quote && <i>“{quote}”</i>}{quote ? ' · ' : 'Law: '}{link}</>
        : 'From the firm’s standard list: the law text we hold does not name it.'}
    </p>
  );
}
