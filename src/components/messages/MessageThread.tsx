'use client';

import { Fragment, useCallback, useEffect, useRef, useState } from 'react';
import { apiJson, Message, MessageThread as Thread } from '@/lib/api';
import { supabase } from '@/lib/supabaseClient';
import ui from '@/components/ui/ui.module.css';
import s from './MessageThread.module.css';

const MAX = 4000;
const BACKUP_REFRESH_MS = 20000;   // in case the live connection drops

/**
 * Calls `onChange` whenever a message is sent or read. `filter` picks the messages, e.g. `person_id=eq.<id>`
 * for one conversation or `case_id=eq.<id>` for a whole case. Supabase Realtime applies the database rules,
 * so each side only hears about conversations it may see.
 */
export function useLiveMessages(filter: string | null | undefined, onChange: () => void) {
  const latest = useRef(onChange);
  useEffect(() => { latest.current = onChange; }, [onChange]);

  useEffect(() => {
    if (!filter) return;
    const channel = supabase
      .channel(`messages-${filter}-${Math.random().toString(36).slice(2)}`)
      .on('postgres_changes', { event: '*', schema: 'verdikt', table: 'messages', filter }, () => latest.current())
      .subscribe();
    const backup = setInterval(() => latest.current(), BACKUP_REFRESH_MS);
    return () => { clearInterval(backup); supabase.removeChannel(channel); };
  }, [filter]);
}

function dayLabel(iso: string): string {
  const d = new Date(iso);
  const today = new Date();
  const yesterday = new Date(); yesterday.setDate(today.getDate() - 1);
  if (d.toDateString() === today.toDateString()) return 'Today';
  if (d.toDateString() === yesterday.toDateString()) return 'Yesterday';
  return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: d.getFullYear() === today.getFullYear() ? undefined : 'numeric' });
}

const time = (iso: string) => new Date(iso).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' });

/** One conversation between a client and their law firm. `me` is the side this screen belongs to. */
export default function MessageThread({ url, me, emptyText, blockedText, onLoaded }: {
  url: string;                      // GET reads (and marks read), POST sends
  me: 'client' | 'firm';
  emptyText: string;
  blockedText?: string;             // shown instead of the writing box, when sending is not possible
  onLoaded?: (t: Thread) => void;
}) {
  const [thread, setThread] = useState<Thread | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [draft, setDraft] = useState('');
  const [sending, setSending] = useState(false);
  const scroller = useRef<HTMLDivElement>(null);
  const count = thread?.messages.length ?? 0;

  const apply = useCallback((t: Thread) => { setThread(t); setError(null); onLoaded?.(t); }, [onLoaded]);
  const load = useCallback(() => {
    apiJson<Thread>(url).then(apply).catch((e: Error) => setError(e.message));
  }, [url, apply]);

  useEffect(() => { load(); }, [load]);
  useLiveMessages(thread && `person_id=eq.${thread.person_id}`, load);

  // Keep the newest message in view.
  useEffect(() => {
    scroller.current?.scrollTo({ top: scroller.current.scrollHeight });
  }, [count]);

  const send = async () => {
    const body = draft.trim();
    if (!body || sending) return;
    setSending(true);
    try {
      apply(await apiJson<Thread>(url, { method: 'POST', body: JSON.stringify({ body }), headers: { 'Content-Type': 'application/json' } }));
      setDraft('');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Your message was not sent. Please try again.');
    } finally {
      setSending(false);
    }
  };

  if (!thread) {
    return <p className={error ? ui.error : ui.muted} role={error ? 'alert' : undefined}>{error ?? 'Loading messages…'}</p>;
  }

  const lastMine = [...thread.messages].reverse().find((m) => m.sender === me);

  return (
    <div className={s.thread}>
      <div ref={scroller} className={s.scroll} aria-live="polite">
        {thread.messages.length === 0 && <p className={s.empty}>{emptyText}</p>}
        {thread.messages.map((m, i) => {
          const prev = thread.messages[i - 1];
          const newDay = !prev || new Date(prev.created_at).toDateString() !== new Date(m.created_at).toDateString();
          const sameAuthor = prev && !newDay && prev.sender === m.sender;
          return (
            <Fragment key={m.id}>
              {newDay && <div className={s.day}><span>{dayLabel(m.created_at)}</span></div>}
              <Bubble m={m} mine={m.sender === me} showName={!sameAuthor} seen={m.id === lastMine?.id && !!m.read_at} />
            </Fragment>
          );
        })}
      </div>

      {blockedText ? (
        <p className={`${ui.hint} ${s.blocked}`}>{blockedText}</p>
      ) : (
        <form className={s.composer} onSubmit={(e) => { e.preventDefault(); send(); }}>
          <textarea
            aria-label="Write a message"
            className={`${ui.textarea} ${s.input}`}
            rows={1}
            maxLength={MAX}
            placeholder="Write a message"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              // Enter sends on a computer; Shift+Enter starts a new line.
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing && window.matchMedia('(pointer: fine)').matches) {
                e.preventDefault();
                send();
              }
            }}
          />
          <button type="submit" className={`${ui.btn} ${ui.primary}`} disabled={!draft.trim() || sending}>
            {sending ? 'Sending…' : 'Send'}
          </button>
        </form>
      )}
      {error && <p className={ui.error} role="alert" style={{ marginTop: 8 }}>{error}</p>}
      {draft.length > MAX - 200 && <p className={ui.hint} style={{ margin: '6px 0 0' }}>{MAX - draft.length} characters left</p>}
    </div>
  );
}

function Bubble({ m, mine, showName, seen }: { m: Message; mine: boolean; showName: boolean; seen: boolean }) {
  return (
    <div className={`${s.row} ${mine ? s.mine : s.theirs}`}>
      {showName && !mine && <span className={s.name}>{m.sender_name}</span>}
      <div className={s.bubble}>{m.body}</div>
      <span className={s.meta}>{time(m.created_at)}{seen ? ' · Seen' : ''}</span>
    </div>
  );
}
