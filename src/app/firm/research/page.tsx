'use client';

import { FormEvent, Suspense, useEffect, useState } from 'react';
import { usePathname, useRouter, useSearchParams } from 'next/navigation';
import { apiJson, FirmDocuments as Docs, ResearchContext, ResearchPassage, ResearchResults, ResearchSource } from '@/lib/api';
import FirmDocuments, { openFirmDocument } from '@/components/research/FirmDocuments';
import ui from '@/components/ui/ui.module.css';

// Legal research: its own section, not part of any case (docs/legal-research.md).
// Version 1 is search only. Every word shown is the stored official text (or the firm's own
// document), with its stored citation. Nothing on this page is written by AI.

const EXAMPLES = ['8 CFR 204.2(a)(2)', 'INA 212(a)(9)(B)', 'evidence of a bona fide marriage', 'affidavit of support income'];
const LONG = 700;        // characters shown before "Show the whole passage"
const SKIP = new Set(['the', 'and', 'for', 'with', 'what', 'when', 'who', 'how', 'does', 'that', 'this', 'from', 'are', 'was', 'can']);

/** The query's words, to mark in the text. Marking only helps the eye; the text itself is unchanged. */
function markWords(query: string): RegExp | null {
  const words = Array.from(new Set(query.toLowerCase().match(/[a-z][a-z-]{2,}/g) ?? [])).filter((w) => !SKIP.has(w));
  if (!words.length) return null;
  return new RegExp(`\\b(${words.map((w) => w.replace(/[-]/g, '\\-')).join('|')})`, 'gi');
}

function Marked({ text, re }: { text: string; re: RegExp | null }) {
  if (!re) return <>{text}</>;
  const parts = text.split(new RegExp(re.source, 'gi'));
  return <>{parts.map((p, i) => (i % 2 ? <mark key={i} style={{ background: '#fdf1c7', color: 'inherit', padding: 0 }}>{p}</mark> : p))}</>;
}

/** What was searched, in a few lines: official law by code (with the exact sections held), then firm documents. */
function searched(library: ResearchSource[]): [string, string, string][] {
  const groups = new Map<string, { sections: string[]; version: string }>();
  for (const s of library) {
    if (s.kind === 'firm') { groups.set(`Firm document: ${s.file_name}`, { sections: [], version: s.version }); continue; }
    const first = s.sections?.[0] ?? s.title;
    const code = first.startsWith('8 U.S.C.') ? 'U.S. Code, Title 8 (INA)' : `${first.split(' CFR ')[0]} CFR`;
    const g = groups.get(code) ?? { sections: [], version: s.version };
    g.sections.push(...(s.sections ?? []).map((x) => x.replace(/^8 U\.S\.C\. |^\d+ CFR /, '')));
    groups.set(code, g);
  }
  return Array.from(groups.entries()).map(([name, g]) => [name, g.sections.join(', '), g.version]);
}

function SourceLine({ p }: { p: ResearchPassage }) {
  const s = p.source;
  return (
    <p className={ui.hint} style={{ margin: '8px 0 0' }}>
      {s.kind === 'firm'
        ? <>Firm document: {s.file_name}{p.page ? `, page ${p.page}` : ''} · added {s.copied_on}</>
        : <>{s.publisher} · {s.version} · copied {s.copied_on}</>}
    </p>
  );
}

function Result({ p, re, onOpen }: { p: ResearchPassage; re: RegExp | null; onOpen: (q: string) => void }) {
  const [all, setAll] = useState(p.text.length <= LONG);
  const [ctx, setCtx] = useState<ResearchContext | null>(null);
  const [ctxOpen, setCtxOpen] = useState(false);
  const [ctxError, setCtxError] = useState<string | null>(null);

  const toggleContext = () => {
    setCtxOpen(!ctxOpen);
    if (!ctx && !ctxOpen) {
      apiJson<ResearchContext>(`/api/v2/research/passages/${p.id}`).then(setCtx).catch((e: Error) => setCtxError(e.message));
    }
  };
  const firm = p.source.kind === 'firm';
  const shown = all ? p.text : p.text.slice(0, p.text.lastIndexOf(' ', LONG));

  return (
    <article style={{ border: '1px solid #e6e3db', borderRadius: 10, background: '#fdfcf9', padding: 16 }}>
      <div className={ui.spread} style={{ marginBottom: 4, alignItems: 'flex-start' }}>
        <div style={{ minWidth: 0 }}>
          <span style={{ fontWeight: 700, overflowWrap: 'anywhere' }}>{p.citation}</span>
          {p.ina && <span className={ui.muted}> · {p.ina}</span>}
        </div>
        <span className={`${ui.badge} ${firm ? ui.badgeWarn : ui.badgeInfo}`}>{firm ? 'Firm document' : 'Official law'}</span>
      </div>
      <p className={ui.hint} style={{ margin: '0 0 8px' }}>
        {p.section_heading}{p.heading ? ` · ${p.heading}` : ''}
      </p>
      {p.lead_in && <p className={ui.hint} style={{ margin: '0 0 6px', fontStyle: 'italic' }}>{p.lead_in}</p>}
      <p style={{ margin: 0, fontFamily: 'var(--serif)', fontSize: 15, lineHeight: 1.65, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>
        <Marked text={shown} re={re} />{!all && ' …'}
      </p>
      {p.footnotes.map((f) => <p key={f} className={ui.hint} style={{ margin: '8px 0 0' }}>Official footnote: {f}</p>)}
      <SourceLine p={p} />

      <div className={ui.row} style={{ marginTop: 10 }}>
        {!all && <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} onClick={() => setAll(true)}>Show the whole passage</button>}
        <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} onClick={toggleContext} aria-expanded={ctxOpen}>
          {ctxOpen ? 'Hide context' : 'Context'}
        </button>
        {p.read_url && <a href={p.read_url} target="_blank" rel="noopener noreferrer" className={ui.small}>Official text ↗</a>}
        {firm && <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} onClick={() => openFirmDocument(p.source.id)}>Open file</button>}
      </div>

      {ctxOpen && (
        <div style={{ marginTop: 12, paddingTop: 12, borderTop: '1px solid #e6e3db' }}>
          {ctxError && <p className={ui.error}>{ctxError}</p>}
          {!ctx && !ctxError && <p className={ui.muted}>Loading…</p>}
          {ctx && (
            <div className={ui.stackSm}>
              <div>
                <p className={ui.label} style={{ margin: '0 0 4px' }}>Part of</p>
                {ctx.parents.length === 0
                  ? <p className={ui.hint} style={{ margin: 0 }}>{p.section}: {p.section_heading}</p>
                  : ctx.parents.map((x) => (
                    <p key={x.id} style={{ margin: '0 0 2px' }}>
                      <button type="button" className={ui.link} onClick={() => onOpen(x.citation)}>{x.citation}</button>
                      {x.heading && <span className={ui.hint}> · {x.heading}</span>}
                    </p>
                  ))}
              </div>
              <div className={ui.row}>
                {ctx.before && <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} onClick={() => onOpen(ctx.before!.citation)}>← {ctx.before.citation}</button>}
                {ctx.after && <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} onClick={() => onOpen(ctx.after!.citation)}>{ctx.after.citation} →</button>}
              </div>
            </div>
          )}
        </div>
      )}
    </article>
  );
}

function Research() {
  const router = useRouter();
  const pathname = usePathname();
  const q = useSearchParams().get('q') ?? '';
  const [draft, setDraft] = useState(q);
  const [shownQ, setShownQ] = useState(q);
  const [result, setResult] = useState<{ q: string; data?: ResearchResults; error?: string } | null>(null);
  const [docs, setDocs] = useState<Docs | null>(null);
  const [docsOpen, setDocsOpen] = useState(false);

  useEffect(() => {
    apiJson<Docs>('/api/v2/research/documents').then(setDocs).catch(() => setDocs(null));
  }, []);

  // The search lives in the address (?q=), so Back works and a search can be shared with a colleague.
  if (q !== shownQ) { setShownQ(q); setDraft(q); }        // the box follows the address (Back, examples)
  const searching = q.trim().length >= 2;
  useEffect(() => {
    if (!searching) return;
    let live = true;
    apiJson<ResearchResults>(`/api/v2/research/search?q=${encodeURIComponent(q)}`)
      .then((d) => { if (live) setResult({ q, data: d }); })
      .catch((e: Error) => { if (live) setResult({ q, error: e.message }); });
    return () => { live = false; };
  }, [q, searching]);
  // Results are shown only for the question in the address: never an older question's results.
  const current = searching && result?.q === q ? result : null;
  const data = current?.data ?? null;
  const error = current?.error ?? null;
  const loading = searching && !current;

  const go = (text: string) => {
    const t = text.trim();
    router.push(t ? `${pathname}?q=${encodeURIComponent(t)}` : pathname);
    window.scrollTo({ top: 0 });
  };
  const submit = (e: FormEvent) => { e.preventDefault(); go(draft); };
  const re = data ? markWords(data.query) : null;

  return (
    <div className={ui.page}>
      <div className={ui.pageHeader}>
        <div>
          <h1 className={ui.h1}>Legal research</h1>
          <p className={ui.lead}>
            Official text, word for word, with its exact citation.
          </p>
        </div>
        {docs && (
          <button type="button" className={`${ui.btn} ${ui.secondary}`} onClick={() => setDocsOpen(!docsOpen)} aria-expanded={docsOpen}>
            Firm documents ({docs.documents.length})
          </button>
        )}
      </div>

      {docs && docsOpen && <FirmDocuments data={docs} onChange={setDocs} />}

      <form onSubmit={submit} className={ui.row} style={{ marginBottom: 8, alignItems: 'stretch' }} role="search">
        <input
          className={ui.input}
          style={{ flex: '1 1 260px', minWidth: 0 }}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="For example 8 CFR 204.2(a)(2), INA 212(a)(9)(B), or “evidence of a bona fide marriage”"
          aria-label="Search the law"
          maxLength={300}
        />
        <button type="submit" className={`${ui.btn} ${ui.primary}`} disabled={draft.trim().length < 2 || loading}>
          {loading ? 'Searching…' : 'Search'}
        </button>
      </form>

      {!q && (
        <div className={ui.row} style={{ marginBottom: 16 }}>
          <span className={ui.hint}>Try:</span>
          {EXAMPLES.map((x) => (
            <button key={x} type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} onClick={() => go(x)}>{x}</button>
          ))}
        </div>
      )}

      {error && <p className={ui.error} style={{ marginTop: 12 }}>{error}</p>}

      {data && !loading && (
        <div className={ui.stack} style={{ marginTop: 16 }}>
          {data.citations_not_found.map((c) => (
            <p key={c} className={ui.warning}>{c} is not in the library. Check the citation, or read it on the official site.</p>
          ))}

          {data.checked === false && (
            <p className={ui.warning}>
              The relevance check did not run, so this search used words only. It can miss a passage or show one about something else. Search again in a few minutes.
            </p>
          )}

          {data.results.length > 0 ? (
            <>
              <p className={ui.muted} style={{ margin: 0 }}>
                {data.results.length} passage{data.results.length === 1 ? '' : 's'}, best match first
              </p>
              {data.results.map((p) => <Result key={p.id} p={p} re={re} onOpen={go} />)}
            </>
          ) : (
            <section className={ui.card}>
              <h2 className={ui.h2} style={{ marginBottom: 6 }}>No source found in the library</h2>
              <p className={ui.muted} style={{ marginTop: 0 }}>
                Tidy Matter does not guess. Try other words or a citation. These are the sources it searched:
              </p>
              <ul className={ui.list}>
                {searched(data.library ?? []).map(([name, sections, version]) => (
                  <li key={name} className={ui.listItem}>
                    <span style={{ fontWeight: 600 }}>{name}</span>
                    {sections && <span>: {sections}</span>}
                    <span className={ui.hint}> · {version}</span>
                  </li>
                ))}
              </ul>
              <p className={ui.hint} style={{ marginBottom: 0 }}>
                Not in the library yet: the USCIS Policy Manual and the Foreign Affairs Manual (9 FAM).
              </p>
            </section>
          )}
        </div>
      )}

      <p className={ui.hint} style={{ marginTop: 24 }}>
        Tidy Matter shows the law. How it applies to a client is the lawyer’s judgment.
      </p>
    </div>
  );
}

export default function ResearchPage() {
  return (
    <Suspense>
      <Research />
    </Suspense>
  );
}
