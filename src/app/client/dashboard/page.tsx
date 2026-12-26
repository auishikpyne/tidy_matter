'use client';

import Link from 'next/link';
import { useCallback, useEffect, useRef, useState } from 'react';
import { apiJson, MyCase, MyDocument, MyItem } from '@/lib/api';
import { Badge, formatDate } from '@/components/ui/status';
import Interview from '@/components/intake/Interview';
import ui from '@/components/ui/ui.module.css';
import s from './page.module.css';

const ACCEPT = 'application/pdf,image/jpeg,image/png,image/webp,image/tiff';
const MAX_MB = 25;     // the same limit as the server (backend/file_safety.py)

const notSent = (d: MyDocument) => d.submitted_at === null;

/** What this document request means for the client right now, in plain words. */
function itemState(item: MyItem, docs: MyDocument[]): [React.ComponentProps<typeof Badge>['tone'], string] {
  if (item.status === 'accepted') return ['ok', 'Accepted'];
  const unsent = docs.filter(notSent);
  if (unsent.length) {
    // A problem found in a file not sent yet comes first: "Ready to send" next to a warning would confuse.
    const levels = unsent.flatMap((d) => d.check_messages.map((m) => m.level));
    if (levels.includes('blocking')) return ['bad', 'Please replace'];
    if (levels.length) return ['warn', 'Please check'];
    return ['info', 'Ready to send'];
  }
  if (item.status === 'rejected') return ['bad', 'Please upload again'];
  if (item.status === 'uploaded') return ['neutral', 'Sent'];
  return item.required ? ['warn', 'Needed'] : ['neutral', 'Optional'];
}

function ItemCard({ item, docs, onChange }: { item: MyItem; docs: MyDocument[]; onChange: (c: MyCase) => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tone, label] = itemState(item, docs);

  const waiting = docs.filter(notSent);
  const lastSent = docs.find((d) => !notSent(d));
  const rejectedNote = item.status === 'rejected' && lastSent?.review_status === 'rejected' ? lastSent.review_note : null;
  const canUpload = item.status !== 'accepted' && item.status !== 'waived';

  const upload = async (file: File) => {
    setError(null);
    if (file.size > MAX_MB * 1024 * 1024) {
      setError(`This file is larger than ${MAX_MB} MB. Please choose a smaller file or take a photo instead.`);
      return;
    }
    setBusy(true);
    const form = new FormData();
    form.append('checklist_item_id', item.id);
    form.append('file', file);
    try {
      onChange(await apiJson<MyCase>('/api/v2/me/documents', { method: 'POST', body: form }));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'The upload failed. Please try again.');
    } finally {
      setBusy(false);
      if (input.current) input.current.value = '';
    }
  };

  const remove = async (doc: MyDocument) => {
    setBusy(true);
    setError(null);
    try {
      onChange(await apiJson<MyCase>(`/api/v2/me/documents/${doc.id}/withdraw`, { method: 'POST' }));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'The file was not removed. Please try again.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <li className={`${ui.card} ${s.item}`}>
      <div className={s.itemHead}>
        <h3 className={s.itemName}>{item.name}</h3>
        <Badge tone={tone}>{label}</Badge>
      </div>
      {item.instructions && item.status !== 'accepted' && <p className={s.instructions}>{item.instructions}</p>}

      {rejectedNote && waiting.length === 0 && (
        <p className={ui.error} style={{ marginTop: 10 }}><strong>Your law firm says:</strong> {rejectedNote}</p>
      )}

      {(waiting.length > 0 || lastSent) && (
        <ul className={s.files}>
          {waiting.map((d) => (
            <li key={d.id}>
              <div className={s.file}>
                <span className={s.fileName}>{d.original_filename}</span>
                <span className={s.fileMeta}>Not sent yet</span>
                <button type="button" className={`${ui.link} ${s.remove}`} disabled={busy} onClick={() => remove(d)}>Remove</button>
              </div>
              <CheckMessages d={d} />
            </li>
          ))}
          {lastSent && waiting.length === 0 && !rejectedNote && (
            <li>
              <div className={s.file}>
                <span className={s.fileName}>{lastSent.original_filename}</span>
                <span className={s.fileMeta}>Sent {formatDate(lastSent.submitted_at!)}</span>
              </div>
              {item.status !== 'accepted' && <CheckMessages d={lastSent} />}
            </li>
          )}
        </ul>
      )}

      {error && <p className={ui.error} role="alert" style={{ marginTop: 10 }}>{error}</p>}

      {canUpload && (
        <div className={s.uploadRow}>
          <input ref={input} type="file" accept={ACCEPT} hidden
                 onChange={(e) => { const f = e.target.files?.[0]; if (f) upload(f); }} />
          <button
            type="button"
            className={`${ui.btn} ${waiting.length || item.status === 'uploaded' ? ui.secondary : ui.primary} ${s.uploadBtn}`}
            disabled={busy}
            onClick={() => input.current?.click()}
          >
            {busy ? 'Please wait…' : waiting.length || item.status === 'uploaded' ? 'Add another file'
              : item.status === 'rejected' ? 'Upload a new file' : 'Upload or take a photo'}
          </button>
          {!waiting.length && item.status !== 'uploaded' && <span className={ui.hint}>PDF or photo, up to {MAX_MB} MB</span>}
        </div>
      )}
    </li>
  );
}

function CheckMessages({ d }: { d: MyDocument }) {
  if (d.checking) return <p className={s.checking} role="status">Checking your file…</p>;
  return (
    <>
      {d.check_messages.map((m) => (
        <p key={m.message} className={m.level === 'blocking' ? ui.error : ui.warning} style={{ marginTop: 8 }}>{m.message}</p>
      ))}
    </>
  );
}

/** One notice at a time, closed with "Got it". */
function Notice({ data, onClose }: { data: MyCase; onClose: () => void }) {
  // "All accepted" is already said by the page itself, so only the new list gets a notice,
  // and only until the client first sends files.
  const kinds = new Set(data.notices.map((n) => n.kind));
  if (!kinds.has('list_sent') || data.submit.missing.length === 0 || data.submit.last_submitted_at) return null;
  return (
    <div className={`${ui.info} ${s.notice}`} role="status">
      <div><strong>Your document list is ready</strong><br />Upload each document below, then send them to your law firm.</div>
      <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} onClick={onClose}>Got it</button>
    </div>
  );
}

/** The firm asked for addresses, work and parents: a clear way in, and a quiet note once sent. */
function DetailsCard({ data }: { data: MyCase }) {
  const { sent_at: sent, submitted_at: done } = data.followup;
  if (!sent) return null;
  if (done) {
    return (
      <Link href="/client/details" className={`${ui.card} ${s.detailsDone}`}>
        <span>Your details were sent on {formatDate(done)}</span>
        <span className={s.arrow} aria-hidden>See answers →</span>
      </Link>
    );
  }
  return (
    <section className={`${ui.card} ${s.details}`} aria-labelledby="details-title">
      <div>
        <h2 id="details-title" className={s.statusTitle}>Your law firm needs a few more details</h2>
        <p className={s.statusText}>Your addresses, work and parents, for your forms. About 10 minutes, in 6 short steps.</p>
      </div>
      <Link href="/client/details" className={`${ui.btn} ${ui.primary} ${s.detailsBtn}`}>Answer the questions</Link>
    </section>
  );
}

interface Group { id: string; name: string; mine: boolean; items: MyItem[] }

/** The documents for one person. With family on the case, each person gets a heading. */
function PersonGroup({ group, several, docsFor, onChange }: {
  group: Group; several: boolean; docsFor: (i: MyItem) => MyDocument[]; onChange: (c: MyCase) => void;
}) {
  const first = group.name.split(' ')[0];
  const required = group.items.filter((i) => i.required);
  const optional = group.items.filter((i) => !i.required);
  const id = `g-${group.id}`;
  return (
    <section aria-labelledby={id} className={several ? s.person : undefined}>
      {several && (
        <header className={s.personHead}>
          <h2 id={id} className={ui.h2}>{group.mine ? 'Your documents' : `Documents for ${group.name}`}</h2>
          {!group.mine && <p className={s.statusText}>{first} does not have a sign-in, so please upload these for {first}.</p>}
        </header>
      )}
      {required.length > 0 && (
        <>
          <h3 id={several ? undefined : id} className={s.groupTitle}>Needed <span>{required.length}</span></h3>
          <ul className={s.items}>
            {required.map((item) => <ItemCard key={item.id} item={item} docs={docsFor(item)} onChange={onChange} />)}
          </ul>
        </>
      )}
      {optional.length > 0 && (
        <>
          <h3 className={s.groupTitle}>Only if it applies to {group.mine ? 'you' : first} <span>{optional.length}</span></h3>
          <ul className={s.items}>
            {optional.map((item) => <ItemCard key={item.id} item={item} docs={docsFor(item)} onChange={onChange} />)}
          </ul>
        </>
      )}
    </section>
  );
}

// The client's view: which documents their law firm needs, and what happened to each one.
export default function ClientDashboard() {
  const [data, setData] = useState<MyCase | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState<string | null>(null);

  const load = useCallback(() => {
    apiJson<MyCase>('/api/v2/me/case').then(setData).catch((e: Error) => setError(e.message));
  }, []);
  useEffect(() => { load(); }, [load]);

  // While a file is being checked, look again every few seconds.
  const checking = data?.documents.some((d) => d.checking) ?? false;
  useEffect(() => {
    if (!checking) return;
    const t = setInterval(load, 4000);
    return () => clearInterval(t);
  }, [checking, load]);

  const closeNotices = async () => {
    setData((d) => d && { ...d, notices: [] });
    await apiJson('/api/v2/me/notifications/read', { method: 'POST' }).catch(() => {});
  };

  const submit = async () => {
    setSending(true);
    setSendError(null);
    try {
      setData(await apiJson<MyCase>('/api/v2/me/documents/submit', { method: 'POST' }));
      setConfirming(false);
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } catch (e) {
      setSendError(e instanceof Error ? e.message : 'Your documents were not sent. Please try again.');
    } finally {
      setSending(false);
    }
  };

  if (error) return <div className={`${ui.page} ${ui.narrow}`}><p className={ui.error} role="alert">{error}</p></div>;
  if (!data) return <div className={`${ui.page} ${ui.narrow}`}><p className={ui.muted}>Loading your case…</p></div>;

  const firstName = data.person.full_name.split(' ')[0];
  const ready = data.intake_complete && data.document_list_ready;
  const docsFor = (item: MyItem) => data.documents.filter((d) => d.checklist_item_id === item.id);
  // One client per case uploads for everyone: their own documents first, then each family member's.
  const groups = data.checklist.reduce<Group[]>((out, item) => {
    let g = out.find((x) => x.id === item.person_id);
    if (!g) out.push(g = { id: item.person_id, name: item.person_name, mine: item.person_id === data.person.id, items: [] });
    g.items.push(item);
    return out;
  }, []);
  const required = data.checklist.filter((i) => i.required);
  const accepted = required.filter((i) => i.status === 'accepted').length;
  const allAccepted = required.length > 0 && accepted === required.length && data.submit.new_files === 0;
  const { new_files: newFiles, missing, can_submit: canSubmit, last_submitted_at: lastSent } = data.submit;
  const withFile = required.length - missing.length;
  const inReview = !!lastSent && newFiles === 0 && missing.length === 0 && !allAccepted;

  const lead = !data.intake_complete
    ? 'First, please answer a few short questions about your case. It takes about 10 minutes.'
    : !data.document_list_ready ? 'Thank you for answering the questions.'
      : allAccepted ? 'Your law firm has accepted all your documents.'
        : inReview ? 'Your law firm is reviewing your documents.'
          : 'Upload the documents below. When they are all here, send them to your law firm.';

  return (
    <div className={`${ui.page} ${ui.narrow} ${ready && !allAccepted && !inReview ? s.roomForBar : ''}`}>
      <header className={s.top}>
        <p className={ui.eyebrow}>{data.firm_name}</p>
        <h1 className={ui.h1}>Hello, {firstName}</h1>
        <p className={ui.lead}>{lead}</p>
      </header>

      {data.intake_complete && <div style={{ marginBottom: 12 }}><DetailsCard data={data} /></div>}

      {!data.intake_complete ? (
        <Interview onComplete={load} />
      ) : !data.document_list_ready ? (
        <div className={ui.card}>
          <h2 className={ui.h2}>Your lawyer is reviewing your answers</h2>
          <p className={ui.muted} style={{ margin: '8px 0 0' }}>
            We will email you when your document list is ready. You do not need to do anything now.
          </p>
        </div>
      ) : (
        <div className={ui.stack}>
          <Notice data={data} onClose={closeNotices} />

          {data.unread_messages > 0 && (
            <Link href="/client/messages" className={`${ui.info} ${s.messageNote}`}>
              <span>You have {data.unread_messages === 1 ? 'a new message' : `${data.unread_messages} new messages`} from your law firm.</span>
              <span className={s.arrow} aria-hidden>Read →</span>
            </Link>
          )}

          {/* Where things stand */}
          <section className={`${ui.card} ${s.status}`} aria-label="Your progress">
            {allAccepted ? (
              <>
                <h2 className={s.statusTitle}>All {required.length} required documents accepted</h2>
                <p className={s.statusText}>You do not need to do anything now. We will let you know if your law firm needs more.</p>
              </>
            ) : inReview ? (
              <>
                <h2 className={s.statusTitle}>Sent on {formatDate(lastSent!)}</h2>
                <p className={s.statusText}>
                  {accepted} of {required.length} accepted so far. If something needs fixing, we will email you and show it here.
                </p>
              </>
            ) : (
              <>
                <h2 className={s.statusTitle}>{withFile} of {required.length} required documents uploaded</h2>
                <p className={s.statusText}>
                  {lastSent ? 'Upload the files your law firm asked for, then send them.' : 'Nothing is sent to your law firm until you press Send.'}
                </p>
              </>
            )}
            <div className={s.bar} aria-hidden>
              <div style={{ width: `${required.length ? ((allAccepted || inReview ? accepted : withFile) / required.length) * 100 : 0}%` }}
                   className={allAccepted || inReview ? s.barOk : s.barFill} />
            </div>
          </section>

          {!allAccepted && (
            <details className={`${ui.card} ${s.tips}`}>
              <summary>Tips for clear photos</summary>
              <ul>
                <li>Use good light and avoid shadows and glare.</li>
                <li>Make sure all four corners of the page are visible.</li>
                <li>Hold the phone straight above the page so all text is sharp.</li>
                <li>For a document not in English, also upload its full certified English translation.</li>
              </ul>
            </details>
          )}

          {groups.map((g) => (
            <PersonGroup key={g.id} group={g} several={groups.length > 1} docsFor={docsFor} onChange={setData} />
          ))}
        </div>
      )}

      {/* Send bar: always in reach while there is something to send */}
      {ready && !allAccepted && !inReview && (
        <div className={s.sendBar} role="region" aria-label="Send to your law firm">
          <div className={s.sendInner}>
            {confirming ? (
              <>
                <p className={s.sendText}>
                  <strong>Send {newFiles} file{newFiles === 1 ? '' : 's'} to {data.firm_name}?</strong>
                  <span>After sending, you cannot remove them.</span>
                </p>
                <div className={s.sendActions}>
                  <button type="button" className={`${ui.btn} ${ui.secondary}`} onClick={() => setConfirming(false)} disabled={sending}>Cancel</button>
                  <button type="button" className={`${ui.btn} ${ui.good}`} onClick={submit} disabled={sending}>{sending ? 'Sending…' : 'Yes, send'}</button>
                </div>
              </>
            ) : (
              <>
                <p className={s.sendText}>
                  {canSubmit ? <strong>{newFiles} file{newFiles === 1 ? '' : 's'} ready to send</strong>
                    : missing.length > 0 ? <><strong>{missing.length} still needed</strong><span>{missing.join(', ')}</span></>
                      : <strong>Upload your files first</strong>}
                </p>
                <button type="button" className={`${ui.btn} ${ui.primary}`} disabled={!canSubmit} onClick={() => setConfirming(true)}>
                  Send to my law firm
                </button>
              </>
            )}
          </div>
          {sendError && <p className={ui.error} role="alert" style={{ margin: '8px auto 0', maxWidth: 720 }}>{sendError}</p>}
        </div>
      )}
    </div>
  );
}
