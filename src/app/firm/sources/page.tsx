'use client';

import { useEffect, useMemo, useState } from 'react';
import { apiJson, LegalSource, Passage } from '@/lib/api';
import PassageText from '@/components/legal/PassageText';
import ui from '@/components/ui/ui.module.css';

// Read-only: every passage of official law the strategy may use, exactly as copied,
// with where it came from, which version, and its fingerprint.
export default function SourcesPage() {
  const [data, setData] = useState<{ sources: LegalSource[]; passages: Passage[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [q, setQ] = useState('');

  useEffect(() => {
    apiJson<{ sources: LegalSource[]; passages: Passage[] }>('/api/v2/legal/library').then(setData).catch((e: Error) => setError(e.message));
  }, []);

  const sections = useMemo(() => {
    if (!data) return [];
    const needle = q.trim().toLowerCase();
    const hits = data.passages.filter((p) => !needle || p.citation.toLowerCase().includes(needle) ||
      (p.ina ?? '').toLowerCase().includes(needle) || p.text.toLowerCase().includes(needle) || p.heading.toLowerCase().includes(needle));
    const groups = new Map<string, Passage[]>();
    hits.forEach((p) => groups.set(p.section, [...(groups.get(p.section) ?? []), p]));
    return Array.from(groups.entries());
  }, [data, q]);

  if (!data) return <div className={ui.page}><p className={error ? ui.error : ui.muted}>{error ?? 'Loading sources…'}</p></div>;

  return (
    <div className={ui.page}>
      <div className={ui.pageHeader}>
        <div>
          <h1 className={ui.h1}>Sources</h1>
        </div>
      </div>

      <section className={ui.card} style={{ marginBottom: 16 }}>
        <h2 className={ui.h2} style={{ marginBottom: 8 }}>Where the text comes from</h2>
        <ul className={ui.list}>
          {data.sources.map((s) => (
            <li key={s.id} className={ui.listItem}>
              <p style={{ margin: 0, fontWeight: 600 }}>{s.title}</p>
              <p className={ui.muted} style={{ margin: '2px 0 0' }}>{s.publisher} · {s.version} · copied {s.copied_on}</p>
              {s.read_note && <p className={ui.hint} style={{ margin: '2px 0 0' }}>{s.read_note}</p>}
            </li>
          ))}
        </ul>
      </section>

      <label className={ui.field} style={{ marginBottom: 16 }}>
        <span className={ui.label}>Search by citation or words</span>
        <input className={ui.input} value={q} onChange={(e) => setQ(e.target.value)} placeholder="For example 204.2(a)(2), INA 204, or “prior marriage”" />
      </label>

      {sections.length === 0 && <p className={ui.muted}>No passage matches.</p>}
      <div className={ui.stack}>
        {sections.map(([section, passages]) => (
          <details key={section} className={ui.card} open={q.trim().length > 0}>
            <summary style={{ cursor: 'pointer' }}>
              <span className={ui.h3}>{section}: {passages[0].section_heading}</span>
              <span className={ui.muted}> · {passages.length} passage{passages.length === 1 ? '' : 's'}</span>
            </summary>
            <div className={ui.stackSm} style={{ marginTop: 12 }}>
              {passages.map((p) => <PassageText key={p.citation} passage={p} compact />)}
            </div>
          </details>
        ))}
      </div>
    </div>
  );
}
