'use client';

import { useState } from 'react';
import { Passage } from '@/lib/api';
import ui from '@/components/ui/ui.module.css';

/** Find `quote` in `text`, ignoring differences in spacing only. Returns [start, end] in `text`, or null. */
function locate(text: string, quote: string): [number, number] | null {
  const chars: number[] = [];
  let squashed = '';
  for (let i = 0; i < text.length; i++) {
    if (!/\s/.test(text[i])) { squashed += text[i]; chars.push(i); }
  }
  const q = quote.replace(/\s+/g, '');
  const at = q ? squashed.indexOf(q) : -1;
  if (at < 0) return null;
  return [chars[at], chars[at + q.length - 1] + 1];
}

const LONG = 700;      // characters before a passage is shortened
const CONTEXT = 160;  // characters kept around each quoted phrase
const PREVIEW = 360;  // characters kept when nothing is quoted

/** Move `at` by `by` characters, then out to the nearest space so no word is cut. */
function widen(text: string, at: number, by: number): number {
  let i = Math.max(0, Math.min(text.length, at + by));
  if (by < 0) { while (i > 0 && !/\s/.test(text[i - 1])) i--; }
  else { while (i < text.length && !/\s/.test(text[i])) i++; }
  return i;
}

/** Join windows that touch or overlap. */
function merge(ranges: [number, number][]): [number, number][] {
  const out: [number, number][] = [];
  [...ranges].sort((a, b) => a[0] - b[0]).forEach(([s, e]) => {
    const last = out[out.length - 1];
    if (last && s <= last[1] + 40) last[1] = Math.max(last[1], e);
    else out.push([s, e]);
  });
  return out;
}

/**
 * One passage of official text, exactly as copied, with the words a rule relies on highlighted.
 * Shows the citation (and INA number), the link to the official text, and footnotes.
 */
export default function PassageText({ passage, quotes = [], compact = false }:
  { passage: Passage; quotes?: string[]; compact?: boolean }) {
  const spans = quotes.map((q) => locate(passage.text, q)).filter((x): x is [number, number] => x !== null)
    .sort((a, b) => a[0] - b[0]);
  const [full, setFull] = useState(false);
  const text = passage.text;
  const long = text.length > LONG;
  // Long text is shortened to the quoted words with a little context; the full text is one click away.
  const windows: [number, number][] = !long || full ? [[0, text.length]]
    : spans.length ? merge(spans.map(([s, e]) => [widen(text, s, -CONTEXT), widen(text, e, CONTEXT)]))
      : [[0, widen(text, PREVIEW, 0)]];
  const parts: React.ReactNode[] = [];
  windows.forEach(([ws, we], w) => {
    if (ws > 0) parts.push('… ');
    let pos = ws;
    spans.forEach(([s, e], i) => {
      if (s < pos || e > we) return;            // overlapping quote, or outside this window
      parts.push(text.slice(pos, s));
      parts.push(<mark key={`${w}-${i}`} style={{ background: '#fdf1c7', color: 'inherit', padding: '0 1px' }}>{text.slice(s, e)}</mark>);
      pos = e;
    });
    parts.push(text.slice(pos, we));
    if (we < text.length) parts.push(' …');
    if (w < windows.length - 1) parts.push('\n');
  });
  const missing = quotes.length - spans.length;

  return (
    <div style={{ border: '1px solid #e6e3db', borderRadius: 10, background: '#fdfcf9', padding: compact ? 12 : 16 }}>
      <div className={ui.spread} style={{ marginBottom: 6 }}>
        <div>
          <span style={{ fontWeight: 700 }}>{passage.citation}</span>
          {passage.ina && <span className={ui.muted}> · {passage.ina}</span>}
        </div>
        <a href={passage.read_url} target="_blank" rel="noopener noreferrer" className={ui.small}>Official text ↗</a>
      </div>
      <p className={ui.hint} style={{ margin: '0 0 8px' }}>
        {passage.section}: {passage.section_heading}{passage.heading ? ` · ${passage.num} ${passage.heading}` : ''}
      </p>
      <p style={{ margin: 0, fontFamily: 'var(--serif)', fontSize: 15, lineHeight: 1.65, whiteSpace: 'pre-wrap' }}>{parts}</p>
      {long && (
        <button type="button" className={`${ui.btn} ${ui.link} ${ui.small}`} style={{ marginTop: 6 }} onClick={() => setFull(!full)}>
          {full ? 'Show less' : 'Show the full text'}
        </button>
      )}
      {passage.footnotes.map((f) => (
        <p key={f} className={ui.hint} style={{ margin: '8px 0 0' }}>Official footnote: {f}</p>
      ))}
      {missing > 0 && (
        <p className={ui.error} style={{ marginTop: 8 }}>A quoted phrase was not found in this text. Do not rely on this rule; report it.</p>
      )}
    </div>
  );
}
