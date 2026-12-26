'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { apiJson, CaseDetail, CaseDocument } from '@/lib/api';
import { formatDate, formatSize } from '@/components/ui/status';
import DocumentCheckPanel from './DocumentCheckPanel';
import ReviewControls from './ReviewControls';
import ui from '@/components/ui/ui.module.css';
import s from './DocumentViewer.module.css';

export interface ViewerEntry {
  doc: CaseDocument;
  itemName: string;
  personName: string;
}

/**
 * See an uploaded file inside the case page, next to its automatic check, and verify or reject it there.
 * The file comes through a private link that stops working after 2 minutes; each document gets a fresh one.
 */
export default function DocumentViewer({ entries, startId, onClose, onChange }: {
  entries: ViewerEntry[];
  startId: string;
  onClose: () => void;
  onChange: (d: CaseDetail) => void;
}) {
  const [id, setId] = useState(startId);
  // The private link of the document shown, or why it could not be opened. Kept with its document id,
  // so a link for one document is never shown for another.
  const [link, setLink] = useState<{ id: string; url?: string; error?: string } | null>(null);
  const [reviewError, setReviewError] = useState<string | null>(null);
  const [fit, setFit] = useState(true);       // image: fit the window, or full size
  const [turn, setTurn] = useState(0);        // image: quarter turns, for photos taken sideways
  const closeBtn = useRef<HTMLButtonElement>(null);

  const index = Math.max(0, entries.findIndex((e) => e.doc.id === id));
  const entry = entries[index];
  const doc = entry?.doc;
  const isImage = doc?.mime_type.startsWith('image/') ?? false;
  const url = link?.id === doc?.id ? link?.url ?? null : null;
  const error = (link?.id === doc?.id ? link?.error : null) ?? reviewError;

  // A fresh private link for each document shown.
  useEffect(() => {
    if (!doc) return;
    let live = true;
    const docId = doc.id;
    apiJson<{ url: string }>(`/api/v2/documents/${docId}/link`)
      .then((r) => { if (live) setLink({ id: docId, url: r.url }); })
      .catch((e: Error) => { if (live) setLink({ id: docId, error: e.message || 'Could not open the file.' }); });
    return () => { live = false; };
  }, [doc?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const go = useCallback((step: number) => {
    const next = entries[index + step];
    if (!next) return;
    setId(next.doc.id);
    setFit(true);
    setTurn(0);
    setReviewError(null);
  }, [entries, index]);

  // Keyboard: Esc closes, arrows move (not while typing a reason).
  useEffect(() => {
    closeBtn.current?.focus();
    const prev = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const onKey = (e: KeyboardEvent) => {
      const typing = e.target instanceof HTMLTextAreaElement || e.target instanceof HTMLInputElement;
      if (e.key === 'Escape') onClose();
      else if (!typing && e.key === 'ArrowRight') go(1);
      else if (!typing && e.key === 'ArrowLeft') go(-1);
    };
    window.addEventListener('keydown', onKey);
    return () => { window.removeEventListener('keydown', onKey); document.body.style.overflow = prev; };
  }, [go, onClose]);

  if (!entry || !doc) return null;

  return (
    <div className={s.backdrop} role="dialog" aria-modal="true" aria-labelledby="viewer-title">
      <div className={s.panel}>
        <header className={s.top}>
          <div className={s.title}>
            <h2 id="viewer-title" className={ui.h3}>{entry.itemName}</h2>
            <span className={ui.hint}>{entry.personName} · {index + 1} of {entries.length}</span>
          </div>
          <div className={s.nav}>
            <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} disabled={index === 0} onClick={() => go(-1)}>
              ← Previous
            </button>
            <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} disabled={index === entries.length - 1} onClick={() => go(1)}>
              Next →
            </button>
            <button ref={closeBtn} type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} onClick={onClose} aria-label="Close the viewer">
              Close
            </button>
          </div>
        </header>

        <div className={s.body}>
          <div className={s.file}>
            {error ? (
              <p className={ui.error} role="alert">{error}</p>
            ) : !url ? (
              <p className={ui.hint} role="status">Opening the file…</p>
            ) : isImage ? (
              <div className={`${s.imageWrap} ${fit ? s.fit : ''}`}>
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={url} alt={`${entry.itemName}, uploaded file ${doc.original_filename}`}
                     className={s.image} style={{ transform: `rotate(${turn * 90}deg)` }}
                     onClick={() => setFit((f) => !f)} />
              </div>
            ) : (
              <iframe key={url} src={url} title={`${entry.itemName}, ${doc.original_filename}`} className={s.pdf} />
            )}
          </div>

          <aside className={s.side}>
            <div>
              <p className={s.fileName}>{doc.original_filename}</p>
              <p className={ui.hint} style={{ margin: '2px 0 0' }}>{formatSize(doc.size_bytes)} · uploaded {formatDate(doc.uploaded_at)}</p>
            </div>
            <div className={ui.row} style={{ gap: 8 }}>
              {isImage && (
                <>
                  <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} onClick={() => setFit((f) => !f)} disabled={!url}>
                    {fit ? 'Full size' : 'Fit to window'}
                  </button>
                  <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} onClick={() => setTurn((t) => (t + 1) % 4)} disabled={!url}>
                    Rotate
                  </button>
                </>
              )}
              {url && <a className={`${ui.btn} ${ui.secondary} ${ui.sm}`} href={url} target="_blank" rel="noopener noreferrer">Open in new tab</a>}
            </div>
            <ReviewControls key={doc.id} doc={doc} onChange={onChange} onError={setReviewError}
                            otherAccepted={entries.some((e) => e.doc.id !== doc.id && e.doc.checklist_item_id === doc.checklist_item_id
                              && e.doc.review_status === 'verified')} />
            <DocumentCheckPanel doc={doc} onChange={onChange} onError={setReviewError} />
          </aside>
        </div>
      </div>
    </div>
  );
}
