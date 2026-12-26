'use client';

import { useEffect, useRef, useState } from 'react';
import { apiJson } from '@/lib/api';
import ui from '@/components/ui/ui.module.css';
import s from './Interview.module.css';

export interface IntakeView {
  complete: boolean;
  answered_by_other: boolean;
  progress: { number: number; total: number } | null;
  messages: { id: string; sender: 'assistant' | 'client'; body: string; created_at: string }[];
}

// The client answers a few questions about their case, one at a time.
// Every answer is checked by their law firm, so the wording stays simple.
export default function Interview({ onComplete }: { onComplete: () => void }) {
  const [view, setView] = useState<IntakeView | null>(null);
  const [text, setText] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const thread = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    apiJson<IntakeView>('/api/v2/me/intake').then(setView).catch((e: Error) => setError(e.message));
  }, []);

  // Keep the newest message in view by scrolling the conversation only, never the whole page.
  useEffect(() => {
    const el = thread.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [view, sending]);

  const send = async () => {
    const answer = text.trim();
    if (!answer || sending) return;
    setSending(true);
    setError(null);
    try {
      const next = await apiJson<IntakeView>('/api/v2/me/intake/reply', {
        method: 'POST',
        body: JSON.stringify({ text: answer }),
      });
      setView(next);
      setText('');
      // Ready for the next answer. On a phone, focusing would pop the keyboard up again; only do it with a mouse.
      if (!next.complete && window.matchMedia('(pointer: fine)').matches) setTimeout(() => box.current?.focus(), 0);
      if (next.complete) onComplete();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Your answer was not sent. Please try again.');
    } finally {
      setSending(false);
    }
  };

  if (!view) {
    return error
      ? <p className={ui.error} role="alert">{error}</p>
      : <p className={ui.muted}>Loading your questions…</p>;
  }

  if (view.answered_by_other) {
    return (
      <div className={ui.card}>
        <h2 className={ui.h2}>Questions answered</h2>
        <p className={ui.muted} style={{ margin: '8px 0 0' }}>
          Your husband or wife has already answered the questions about your case. You do not need to do anything here.
        </p>
      </div>
    );
  }

  const pct = view.complete ? 100 : view.progress ? ((view.progress.number - 1) / view.progress.total) * 100 : 0;

  return (
    <section className={s.wrap} aria-label="Questions about your case">
      <div className={s.head}>
        <h2 className={ui.h3} style={{ fontSize: 16 }}>Questions about your case</h2>
        <span className={ui.muted} style={{ fontSize: 14, whiteSpace: 'nowrap' }}>
          {view.complete ? 'Finished' : ''}
        </span>
      </div>
      <div className={s.bar} aria-hidden><div className={s.barFill} style={{ width: `${pct}%` }} /></div>

      <div ref={thread} className={s.thread} aria-live="polite">
        {view.messages.map((m) => (
          <div key={m.id} className={`${s.msg} ${m.sender === 'client' ? s.client : s.assistant}`}>
            {m.body}
          </div>
        ))}
        {sending && (
          <>
            <div className={`${s.msg} ${s.client}`}>{text.trim()}</div>
            <div className={`${s.msg} ${s.assistant} ${s.typing}`}>Reading your answer…</div>
          </>
        )}
      </div>

      {!view.complete && (
        <>
          {error && <p className={ui.error} role="alert" style={{ margin: '12px 12px 0' }}>{error}</p>}
          <form
            className={s.composer}
            onSubmit={(e) => { e.preventDefault(); send(); }}
          >
            <textarea
              ref={box}
              aria-label="Your answer"
              className={`${ui.input} ${ui.textarea}`}
              placeholder="Type your answer"
              value={text}
              maxLength={2000}
              rows={2}
              disabled={sending}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => {
                // Enter sends on a computer; Shift+Enter makes a new line
                if (e.key === 'Enter' && !e.shiftKey && window.matchMedia('(pointer: fine)').matches) {
                  e.preventDefault();
                  send();
                }
              }}
            />
            <button type="submit" className={`${ui.btn} ${ui.primary} ${s.send}`} disabled={sending || !text.trim()}>
              {sending ? 'Sending…' : 'Send'}
            </button>
          </form>
          <p className={`${ui.hint} ${s.foot}`}>
            Answer in your own words. If a question is not clear, just ask what it means.
          </p>
        </>
      )}
    </section>
  );
}
