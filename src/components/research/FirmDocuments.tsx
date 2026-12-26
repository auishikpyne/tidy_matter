'use client';

import { FormEvent, useRef, useState } from 'react';
import { apiJson, FirmDocuments as Docs } from '@/lib/api';
import ui from '@/components/ui/ui.module.css';

/** Open one of the firm's documents (a link that works for 2 minutes). */
export async function openFirmDocument(id: string) {
  const tab = window.open('', '_blank');       // opened now, so the browser does not block it
  try {
    const { url } = await apiJson<{ url: string }>(`/api/v2/research/documents/${id}/link`);
    if (tab) tab.location.href = url; else window.location.href = url;
  } catch (e) {
    tab?.close();
    alert((e as Error).message);
  }
}

/**
 * The firm's own documents in the research library: list, add (admins and attorneys), remove.
 * They are searched with the law, always labeled "Firm document", and only the firm's staff see them.
 */
export default function FirmDocuments({ data, onChange }: { data: Docs; onChange: (d: Docs) => void }) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [title, setTitle] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);

  const add = async (e: FormEvent) => {
    e.preventDefault();
    if (!file) return;
    setBusy(true); setError(null); setDone(null);
    const form = new FormData();
    form.append('file', file);
    form.append('title', title);
    try {
      const d = await apiJson<Docs>('/api/v2/research/documents', { method: 'POST', body: form });
      onChange(d);
      const blank = d.added?.pages_without_text ?? [];
      setDone(`Added. It is now searched with the law.` +
        (blank.length ? ` Page${blank.length > 1 ? 's' : ''} ${blank.join(', ')} had no readable text (a scan?) and cannot be searched.` : ''));
      setTitle(''); setFile(null);
      if (fileRef.current) fileRef.current.value = '';
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const remove = async (id: string, name: string) => {
    if (!window.confirm(`Remove “${name}” from your firm's documents? It will no longer be searched.`)) return;
    setError(null); setDone(null);
    try {
      onChange(await apiJson<Docs>(`/api/v2/research/documents/${id}/remove`, { method: 'POST' }));
    } catch (err) {
      setError((err as Error).message);
    }
  };

  return (
    <section className={ui.card} style={{ marginBottom: 16 }}>
      <h2 className={ui.h2} style={{ marginBottom: 4 }}>Firm documents</h2>

      {data.can_manage && (
        <form onSubmit={add} className={ui.stackSm} style={{ marginBottom: 12 }}>
          <div className={ui.row} style={{ alignItems: 'stretch' }}>
            <input ref={fileRef} type="file" accept=".pdf,.docx,.txt" aria-label="Choose a file"
              className={ui.input} style={{ flex: '1 1 220px', minWidth: 0 }}
              onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
            <input className={ui.input} style={{ flex: '1 1 220px', minWidth: 0 }} value={title} maxLength={200}
              onChange={(e) => setTitle(e.target.value)} placeholder="Title (optional)" aria-label="Title" />
            <button type="submit" className={`${ui.btn} ${ui.primary}`} disabled={!file || busy}>
              {busy ? 'Adding…' : 'Add document'}
            </button>
          </div>
          <p className={ui.hint} style={{ margin: 0 }}>PDF, Word or text, up to 25 MB.</p>
        </form>
      )}
      {error && <p className={ui.error} style={{ marginBottom: 12 }}>{error}</p>}
      {done && <p className={ui.notice} style={{ marginBottom: 12 }}>{done}</p>}

      {data.documents.length === 0 ? (
        <p className={ui.hint} style={{ margin: 0 }}>No firm documents yet.</p>
      ) : (
        <ul className={ui.list}>
          {data.documents.map((d) => (
            <li key={d.id} className={ui.listItem}>
              <div className={ui.spread}>
                <div style={{ minWidth: 0 }}>
                  <p style={{ margin: 0, fontWeight: 600, overflowWrap: 'anywhere' }}>{d.title}</p>
                  <p className={ui.hint} style={{ margin: '2px 0 0', overflowWrap: 'anywhere' }}>
                    {d.file_name} · added {d.added_on}{d.added_by ? ` by ${d.added_by}` : ''}
                  </p>
                </div>
                <div className={ui.row}>
                  <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} onClick={() => openFirmDocument(d.id)}>Open</button>
                  {data.can_manage && (
                    <button type="button" className={`${ui.btn} ${ui.danger} ${ui.sm}`} onClick={() => remove(d.id, d.title)}>Remove</button>
                  )}
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
