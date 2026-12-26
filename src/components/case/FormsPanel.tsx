'use client';

import { Fragment, useCallback, useEffect, useState } from 'react';
import { apiDownload, apiJson, CaseDetail, FormQuestion, PreparedForm } from '@/lib/api';
import { Badge, formatDate } from '@/components/ui/status';
import BoxesLeft from './BoxesLeft';
import ui from '@/components/ui/ui.module.css';

const cell = { padding: '12px 14px', verticalAlign: 'top' } as const;

const STATE: Record<FormQuestion['state'], [React.ComponentProps<typeof Badge>['tone'], string]> = {
  confirmed: ['ok', 'Confirmed'],
  suggested: ['info', 'To confirm'],
  differs: ['bad', 'Sources differ'],
  missing: ['neutral', 'No answer yet'],
};

/** Agent 5: the forms prepared from the case. The lawyer confirms each answer; only confirmed answers go into the PDF. */
export default function FormsPanel({ detail, goToStrategy, onChange }: { detail: CaseDetail; goToStrategy: () => void; onChange?: () => void }) {
  const caseId = detail.case.id;
  const [forms, setForms] = useState<PreparedForm[] | null>(null);
  const [active, setActive] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [show, setShow] = useState<'todo' | 'all'>('todo');
  const [downloading, setDownloading] = useState(false);
  const [bulkNote, setBulkNote] = useState<string | null>(null);

  const load = useCallback(() => {
    apiJson<{ forms: PreparedForm[] }>(`/api/v2/cases/${caseId}/forms`)
      .then((d) => { setForms(d.forms); setError(null); })
      .catch((e: Error) => setError(e.message));
  }, [caseId]);
  // Load again whenever the case is refreshed (a client may have sent answers since).
  useEffect(() => { load(); }, [load, detail]);

  const replace = (f: PreparedForm) => {
    setForms((all) => all && all.map((x) => (x.id === f.id ? f : x)));
    load();   // the other form may now agree, or disagree, with this one
    // Nothing left to confirm on this form: the case may move to its next step, so refresh the step guide.
    if (!f.counts.suggested && !f.counts.differs) onChange?.();
  };
  const form = forms?.find((f) => f.id === active) ?? forms?.[0] ?? null;

  if (!form) return <section className={ui.card}><p className={error ? ui.error : ui.muted} style={{ margin: 0 }}>{error ?? 'Preparing the forms…'}</p></section>;

  if (form.not_ready) {
    return (
      <section className={ui.card}>
        <h2 className={ui.h2}>Forms</h2>
        <p className={ui.info} style={{ marginTop: 12 }}>
          {form.not_ready} <button type="button" className={ui.link} onClick={goToStrategy}>Open Strategy</button>
        </p>
      </section>
    );
  }

  const c = form.counts;
  const total = form.questions.length;
  const todo = form.questions.filter((q) => q.state !== 'confirmed' || q.sources_differ || q.problem || q.elsewhere);
  const rows = show === 'todo' ? todo : form.questions;
  const url = `/api/v2/cases/${caseId}/forms/${form.id}/answers`;

  const download = async () => {
    setDownloading(true);
    setError(null);
    try { await apiDownload(`/api/v2/cases/${caseId}/forms/${form.id}/pdf`, `${form.name}.pdf`); }
    catch (e) { setError(e instanceof Error ? e.message : 'The PDF could not be made.'); }
    finally { setDownloading(false); }
  };

  // Confirm every suggestion in one part of the form. The server confirms only answers whose sources all agree.
  const confirmPart = async (part: string) => {
    const keys = form.questions.filter((q) => q.part === part && q.state === 'suggested').map((q) => q.key);
    setError(null);
    setBulkNote(null);
    try {
      const res = await apiJson<PreparedForm & { bulk: { confirmed: number; skipped: number } }>(`${url}/bulk`, {
        method: 'POST', body: JSON.stringify({ keys }),
      });
      replace(res);
      setBulkNote(`${res.bulk.confirmed} answer${res.bulk.confirmed === 1 ? '' : 's'} confirmed in ${part}.` +
        (res.bulk.skipped ? ` ${res.bulk.skipped} left for you to check one by one.` : ''));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Not saved. Please try again.');
    }
  };

  return (
    <div className={ui.stack}>
      <ClientQuestions detail={detail} onSent={load} />

      <section className={ui.card} aria-labelledby="form-heading">
        {forms!.length > 1 && (
          <div className={ui.row} role="tablist" aria-label="Form" style={{ gap: 6, marginBottom: 16 }}>
            {forms!.map((f) => (
              <button key={f.id} type="button" role="tab" aria-selected={f.id === form.id}
                      className={`${ui.btn} ${ui.sm} ${f.id === form.id ? ui.primary : ui.secondary}`}
                      onClick={() => { setActive(f.id); setBulkNote(null); }}>
                {f.name} <span style={{ fontWeight: 400, opacity: 0.8 }}>{f.counts.confirmed ?? 0}/{f.questions.length}</span>
              </button>
            ))}
          </div>
        )}

        <div className={ui.cardHeader}>
          <div>
            <h2 id="form-heading" className={ui.h2}>{form.name} <span className={ui.hint} style={{ fontWeight: 400 }}>edition {form.edition}</span></h2>
          </div>
          <button type="button" className={`${ui.btn} ${ui.primary}`} onClick={download} disabled={downloading}>
            {downloading ? 'Preparing PDF…' : 'Download PDF'}
          </button>
        </div>

        <div className={ui.spread} style={{ marginBottom: 12, gap: 12 }}>
          <div className={ui.row} style={{ gap: 8 }}>
            <Badge tone="ok">{c.confirmed ?? 0} of {total} confirmed</Badge>
            {!!c.suggested && <Badge tone="info">{c.suggested} to confirm</Badge>}
            {!!c.differs && <Badge tone="bad">{c.differs} differ</Badge>}
            {!!c.missing && <Badge tone="neutral">{c.missing} no answer yet</Badge>}
          </div>
          <div className={ui.row} role="tablist" aria-label="Show" style={{ gap: 6 }}>
            {(['todo', 'all'] as const).map((v) => (
              <button key={v} type="button" role="tab" aria-selected={show === v}
                      className={`${ui.btn} ${ui.sm} ${show === v ? ui.primary : ui.secondary}`} onClick={() => setShow(v)}>
                {v === 'todo' ? `Needs you (${todo.length})` : `All answers (${total})`}
              </button>
            ))}
          </div>
        </div>

        {error && <p className={ui.error} role="alert" style={{ marginBottom: 12 }}>{error}</p>}
        {bulkNote && <p className={ui.notice} role="status" style={{ marginBottom: 12 }}>{bulkNote}</p>}

        {rows.length === 0 ? (
          <p className={ui.notice} style={{ margin: 0 }}>Every answer Tidy Matter prepares is confirmed. Download the PDF to finish the rest of the form.</p>
        ) : (
          <div className={ui.tableWrap}>
            <table className={ui.table}>
              <thead>
                <tr>
                  <th style={cell}>Question</th>
                  <th style={cell}>Answer</th>
                  <th style={{ ...cell, width: 150 }}>Status</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((q, i) => {
                  const newPart = i === 0 || rows[i - 1].part !== q.part;
                  const toConfirm = newPart ? form.questions.filter((x) => x.part === q.part && x.state === 'suggested').length : 0;
                  return (
                    <Fragment key={q.key}>
                      {newPart && (
                        <tr>
                          <td colSpan={3} style={{ ...cell, background: '#faf9f5' }}>
                            <div className={ui.spread} style={{ gap: 8 }}>
                              <span style={{ fontSize: 13, fontWeight: 600, color: 'var(--ink-2)' }}>{q.part}</span>
                              {toConfirm > 1 && (
                                <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} onClick={() => confirmPart(q.part)}>
                                  Confirm all {toConfirm} suggestions
                                </button>
                              )}
                            </div>
                          </td>
                        </tr>
                      )}
                      <Row q={q} url={url} onSaved={replace} />
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {form.by_hand.length > 0 && (
          <div className={ui.warning} style={{ marginTop: 14 }}>
            <strong>Add by hand</strong>
            <ul style={{ margin: '6px 0 0', paddingLeft: 18, lineHeight: 1.6 }}>
              {form.by_hand.map((t) => <li key={t}>{t}</li>)}
            </ul>
          </div>
        )}

        <BoxesLeft form={form.name} parts={form.left_to_fill} />

        <p className={ui.hint} style={{ margin: '12px 0 0' }}>
          Until the case is approved for filing, every page of the PDF is marked as a draft. Signatures and questions not prepared here stay blank: complete them in the PDF.
        </p>
      </section>
    </div>
  );
}

/** Send the client the follow-up questions (addresses, work, parents), and see where each client stands. */
function ClientQuestions({ detail, onSent }: { detail: CaseDetail; onSent: () => void }) {
  // What this screen just sent; everything else comes from the case, so Refresh shows new answers.
  const [sentNow, setSentNow] = useState<Record<string, { sent: string | null; done: string | null }>>({});
  const state = Object.fromEntries(detail.people.map((p) => [p.id, {
    sent: sentNow[p.id]?.sent ?? p.followup_sent_at,
    done: p.followup_submitted_at ?? sentNow[p.id]?.done ?? null,
  }]));
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const send = async (personId: string) => {
    setBusy(personId);
    setError(null);
    try {
      const res = await apiJson<{ sent_at: string; submitted_at: string | null }>(
        `/api/v2/cases/${detail.case.id}/people/${personId}/followup`, { method: 'POST' });
      setSentNow((old) => ({ ...old, [personId]: { sent: res.sent_at, done: res.submitted_at } }));
      onSent();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Not sent. Please try again.');
    } finally {
      setBusy(null);
    }
  };

  return (
    <section className={ui.card} aria-labelledby="client-questions">
      <h2 id="client-questions" className={ui.h2}>Client questions</h2>
      <ul className={ui.list}>
        {detail.people.map((p) => {
          const st = state[p.id];
          const [tone, label] = st.done ? ['ok', `Answered ${formatDate(st.done)}`] as const
            : st.sent ? ['info', `Sent ${formatDate(st.sent)} · waiting`] as const : ['neutral', 'Not sent'] as const;
          return (
            <li key={p.id} className={ui.listItem}>
              <div className={ui.spread} style={{ gap: 12 }}>
                <div>
                  <strong>{p.full_name}</strong> <span className={ui.hint}>{p.role === 'petitioner' ? 'Petitioner' : 'Beneficiary'}</span>
                </div>
                <div className={ui.row} style={{ gap: 8 }}>
                  <Badge tone={tone}>{label}</Badge>
                  {p.has_portal_access ? (
                    <button type="button" className={`${ui.btn} ${ui.sm} ${st.sent ? ui.secondary : ui.primary}`}
                            disabled={busy === p.id} onClick={() => send(p.id)}
                            title={st.sent ? 'Lets the client change their answers and send them again' : undefined}>
                      {busy === p.id ? 'Sending…' : st.sent ? 'Send again' : 'Send questions'}
                    </button>
                  ) : <span className={ui.hint}>Invite them to the portal first</span>}
                </div>
              </div>
            </li>
          );
        })}
      </ul>
      {error && <p className={ui.error} role="alert" style={{ marginTop: 10 }}>{error}</p>}
    </section>
  );
}

/** Where a missing answer will come from, in plain words. */
function waitingFor(q: FormQuestion): string {
  if (q.comes_from.length) {
    const from = q.comes_from.join(' or ');
    if (from === "the client's answers") return 'From client questions';
    return `From ${from.replace(/\bthe /g, '')}`;
  }
  return q.ask === 'firm' ? 'Firm fills this' : 'Ask the client';
}

function Row({ q, url, onSaved }: { q: FormQuestion; url: string; onSaved: (f: PreparedForm) => void }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tone, label] = STATE[q.state];

  const save = async (value: string, keep = false) => {
    setBusy(true);
    setError(null);
    try {
      onSaved(await apiJson<PreparedForm>(url, { method: 'POST', body: JSON.stringify({ key: q.key, value, keep, seen: q.candidates.map((c) => c.value) }) }));
      setEditing(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Not saved. Please try again.');
    } finally {
      setBusy(false);
    }
  };
  const startEdit = () => { setDraft(q.value ?? q.candidates[0]?.value ?? ''); setEditing(true); setError(null); };

  return (
      <tr>
        <td style={cell}>
          <span className={ui.hint} style={{ marginRight: 6 }}>{q.item}</span>
          <span style={{ fontWeight: 600 }}>{q.label}</span>
          {q.note && q.state !== 'confirmed' && <span className={ui.hint} style={{ display: 'block', marginTop: 4 }}>{q.note}</span>}
        </td>

        <td style={{ ...cell, overflowWrap: 'anywhere' }}>
          {editing ? (
            <Editor q={q} draft={draft} setDraft={setDraft} busy={busy} onSave={() => save(draft)}
                    onBlank={() => save('')} onCancel={() => setEditing(false)} />
          ) : q.state === 'differs' ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
              {q.candidates.map((c, i) => (
                <div key={i} className={ui.row} style={{ gap: 8 }}>
                  <span style={{ fontWeight: 600 }}>{c.shown}</span>
                  <span className={ui.hint}>{c.source}</span>
                  <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} disabled={busy} onClick={() => save(c.value)}>Use this</button>
                </div>
              ))}
              <button type="button" className={ui.link} style={{ alignSelf: 'flex-start', fontSize: 13 }} onClick={startEdit}>Enter another value</button>
            </div>
          ) : q.state === 'missing' ? (
            <div className={ui.row} style={{ gap: 8 }}>
              <span className={ui.hint}>{waitingFor(q)}</span>
              <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} onClick={startEdit}>Enter</button>
              {q.elsewhere && (
                <>
                  <span className={ui.hint} style={{ flexBasis: '100%', color: 'var(--bad)' }}>
                    {q.elsewhere.form} item {q.elsewhere.item} says: {q.elsewhere.shown}. Both must say the same.
                  </span>
                  <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} disabled={busy} onClick={() => save(q.elsewhere!.value)}>
                    Use “{q.elsewhere.shown}” here
                  </button>
                </>
              )}
            </div>
          ) : (
            <>
              <span style={{ fontWeight: 600 }}>{q.shown}</span>
              <span className={ui.hint} style={{ display: 'block', marginTop: 2 }}>
                {q.state === 'confirmed' && q.by && !q.fixed ? `${q.by} · ` : ''}{q.source}
              </span>
              {q.sources_differ && (
                <span className={ui.hint} style={{ display: 'block', marginTop: 4, color: 'var(--warn)' }}>
                  The sources say: {q.candidates.map((c) => `${c.shown} (${c.source})`).join(', ')}
                </span>
              )}
              {q.elsewhere && (
                <span className={ui.hint} style={{ display: 'block', marginTop: 4, color: 'var(--bad)' }}>
                  {q.elsewhere.form} item {q.elsewhere.item} says: {q.elsewhere.shown}. Both must say the same.
                </span>
              )}
              {q.problem && <span className={ui.hint} style={{ display: 'block', marginTop: 4, color: 'var(--bad)' }}>{q.problem}</span>}
              {!q.fixed && (
                <div className={ui.row} style={{ gap: 8, marginTop: 8 }}>
                  {q.sources_differ && (
                    <button type="button" className={`${ui.btn} ${ui.good} ${ui.sm}`} disabled={busy} onClick={() => save(q.value ?? '', true)}>Keep my answer</button>
                  )}
                  {q.state === 'suggested' && !q.problem && (
                    <button type="button" className={`${ui.btn} ${ui.good} ${ui.sm}`} disabled={busy} onClick={() => save(q.value ?? '')}>Confirm</button>
                  )}
                  {q.elsewhere && (q.elsewhere.value || q.optional) && (
                    <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} disabled={busy} onClick={() => save(q.elsewhere!.value)}>
                      {q.elsewhere.value ? `Use “${q.elsewhere.shown}” here` : 'Leave it blank here'}
                    </button>
                  )}
                  <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} onClick={startEdit}>Change</button>
                </div>
              )}
            </>
          )}
          {error && <p className={ui.error} role="alert" style={{ marginTop: 8 }}>{error}</p>}
        </td>

        <td style={cell}><Badge tone={q.problem || q.elsewhere ? 'bad' : q.sources_differ ? 'warn' : tone}>{q.problem ? 'Does not fit' : q.elsewhere ? 'Forms differ' : q.sources_differ ? 'Check again' : label}</Badge></td>
      </tr>
  );
}

function Editor({ q, draft, setDraft, busy, onSave, onBlank, onCancel }: {
  q: FormQuestion; draft: string; setDraft: (v: string) => void; busy: boolean;
  onSave: () => void; onBlank: () => void; onCancel: () => void;
}) {
  const input = q.kind === 'choice' ? (
    <select className={ui.select} value={draft} onChange={(e) => setDraft(e.target.value)} aria-label={q.label}>
      <option value="">Choose…</option>
      {q.choices.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
    </select>
  ) : (
    <input className={ui.input} type={q.kind === 'date' ? 'date' : q.kind === 'email' ? 'email' : q.kind === 'phone' ? 'tel' : 'text'}
           value={draft} aria-label={q.label} maxLength={q.kind === 'state' ? 2 : undefined}
           placeholder={q.kind === 'state' ? 'e.g. NY' : undefined}
           inputMode={q.kind === 'number' || q.kind === 'a_number' || q.kind === 'phone' ? 'numeric' : undefined}
           onChange={(e) => setDraft(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') onSave(); }} autoFocus />
  );
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8, maxWidth: 360 }}>
      {input}
      <div className={ui.row} style={{ gap: 8 }}>
        <button type="button" className={`${ui.btn} ${ui.primary} ${ui.sm}`} disabled={busy || !draft.trim()} onClick={onSave}>Save</button>
        {q.optional && <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} disabled={busy} onClick={onBlank}>None (leave blank)</button>}
        <button type="button" className={ui.link} style={{ fontSize: 13 }} onClick={onCancel}>Cancel</button>
      </div>
    </div>
  );
}
