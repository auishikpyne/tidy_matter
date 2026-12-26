'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import { ApiError, apiJson, Followup, FollowupField, FollowupPart, FollowupSection, FollowupValue } from '@/lib/api';
import { formatDate } from '@/components/ui/status';
import ui from '@/components/ui/ui.module.css';
import s from './page.module.css';

type Draft = Record<string, Record<string, FollowupValue>>;
type Obj = Record<string, string>;

const US = new Set(['us', 'usa', 'u.s.', 'u.s.a.', 'united states', 'united states of america', 'america']);
const isUS = (country = '') => US.has(country.trim().toLowerCase().replace(/\s+/g, ' '));
const today = () => new Date().toISOString().slice(0, 10);

function showDate(v: string) {
  const [y, m, d] = v.split('-').map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' });
}

const shown = (field: FollowupField, answers: Record<string, FollowupValue>) =>
  !field.show_if || answers[field.show_if.field] === field.show_if.value;

/** Which boxes of an object answer to ask now. Addresses ask the country first, then only what fits it. */
function partsToAsk(field: FollowupField, value: Obj): FollowupPart[] {
  const isAddress = field.parts.some((p) => p.id === 'street');
  if (!isAddress) return field.parts;
  const country = value.country ?? '';
  const parts = field.parts.filter((p) => {
    if (p.id === 'state' || p.id === 'zip') return isUS(country);
    if (p.id === 'province' || p.id === 'postal') return !!country && !isUS(country);
    return p.id !== 'country';
  });
  const c = field.parts.find((p) => p.id === 'country');
  return c ? [c, ...parts] : parts;
}

/** One answer in plain words, for the review page. */
function readable(field: FollowupField, v: FollowupValue | undefined): string {
  if (v === undefined || v === '') return '—';
  if (typeof v === 'string') {
    if (field.kind === 'date') return showDate(v);
    return field.choices.find((c) => c.value === v)?.label ?? v;
  }
  if (field.parts.some((p) => p.id === 'birth_city')) return parentLines(field, v);
  const bits = field.parts.filter((p) => v[p.id]).map((p) => {
    const x = v[p.id];
    if (p.kind === 'date') return `${p.id === 'to' ? 'until' : p.id === 'dob' ? 'born' : 'since'} ${showDate(x)}`;
    return p.choices.find((c) => c.value === x)?.label ?? x;
  });
  return bits.length ? bits.join(', ') : '—';
}

/** A parent on the review page, one fact per line: name, then sex and birth, then where they live. */
function parentLines(field: FollowupField, v: Obj): string {
  const label = (id: string) => field.parts.find((p) => p.id === id)?.choices.find((c) => c.value === v[id])?.label ?? v[id];
  const place = (city?: string, country?: string) => [city, country].filter(Boolean).join(', ');
  const name = [v.given, v.middle, v.family].filter(Boolean).join(' ');
  const born = [v.sex && label('sex'), (v.dob || v.birth_city || v.birth_country) &&
    ['born', v.dob && showDate(v.dob), place(v.birth_city, v.birth_country) && `in ${place(v.birth_city, v.birth_country)}`]
      .filter(Boolean).join(' ')].filter(Boolean).join(' · ');
  const lives = place(v.city, v.country) && `Lives in ${place(v.city, v.country)}`;
  return [name, born, lives].filter(Boolean).join('\n') || '—';
}

function Choices({ name, choices, value, onChange, invalid, labelledBy }: {
  name: string; choices: { value: string; label: string }[]; value: string; onChange: (v: string) => void; invalid: boolean;
  labelledBy: string;
}) {
  return (
    <div className={s.choices} role="radiogroup" aria-invalid={invalid} aria-labelledby={labelledBy}>
      {choices.map((c) => (
        <label key={c.value} className={`${s.choice} ${value === c.value ? s.chosen : ''}`}>
          <input type="radio" name={name} value={c.value} checked={value === c.value} onChange={() => onChange(c.value)} />
          {c.label}
        </label>
      ))}
    </div>
  );
}

function Input({ id, kind, value, onChange, maxlen, invalid }: {
  id: string; kind: string; value: string; onChange: (v: string) => void; maxlen?: number | null; invalid: boolean;
}) {
  const type = kind === 'date' ? 'date' : kind === 'phone' ? 'tel' : kind === 'email' ? 'email' : 'text';
  return (
    <input id={id} className={ui.input} type={type} value={value} aria-invalid={invalid}
           maxLength={maxlen ?? undefined} max={kind === 'date' ? today() : undefined}
           autoCapitalize={kind === 'state' ? 'characters' : undefined}
           inputMode={kind === 'phone' ? 'tel' : undefined}
           onChange={(e) => onChange(e.target.value)} />
  );
}

function FieldError({ text }: { text?: string }) {
  return text ? <p className={s.fieldError}>{text}</p> : null;
}

function Question({ field, value, onChange, errors }: {
  field: FollowupField; value: FollowupValue | undefined; onChange: (v: FollowupValue) => void; errors: Record<string, string>;
}) {
  const optional = !field.required && <span className={s.optional}> (if any)</span>;
  if (field.parts.length) {
    const obj: Obj = typeof value === 'object' && value ? value : {};
    const set = (k: string, v: string) => onChange({ ...obj, [k]: v });
    return (
      <fieldset className={s.group}>
        <legend className={s.groupLegend}>{field.label}</legend>
        {field.help && <p className={ui.hint}>{field.help}</p>}
        <div className={s.grid}>
          {partsToAsk(field, obj).map((p) => {
            const id = `${field.id}.${p.id}`;
            // A U.S. address needs its state and ZIP code; the server checks this too.
            const required = p.required || ((p.id === 'state' || p.id === 'zip') && isUS(obj.country));
            // These boxes only show when they apply, so "(U.S. only)" and the like are not needed.
            const label = p.label.replace(/ \((U\.S\. only|outside the U\.S\.)\)$/, '');
            const wide = ['street', 'employer', 'occupation', 'country'].includes(p.id);
            return (
              <div key={p.id} className={`${ui.field} ${wide ? s.wide : ''}`}>
                <label className={ui.label} htmlFor={id} id={`${id}-label`}>
                  {label}{!required && <span className={s.optional}> (if any)</span>}
                </label>
                {p.kind === 'choice' && p.id === 'sex' ? (
                  <Choices name={id} choices={p.choices} value={obj[p.id] ?? ''} onChange={(v) => set(p.id, v)} invalid={!!errors[id]}
                           labelledBy={`${id}-label`} />
                ) : p.kind === 'choice' ? (
                  <select id={id} className={ui.select} value={obj[p.id] ?? ''} onChange={(e) => set(p.id, e.target.value)}>
                    <option value="">None</option>
                    {p.choices.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
                  </select>
                ) : (
                  <Input id={id} kind={p.kind} value={obj[p.id] ?? ''} onChange={(v) => set(p.id, v)} maxlen={p.maxlen} invalid={!!errors[id]} />
                )}
                {p.help && <span className={ui.hint}>{p.help}</span>}
                <FieldError text={errors[id]} />
              </div>
            );
          })}
        </div>
      </fieldset>
    );
  }
  return (
    <div className={ui.field}>
      {field.kind === 'choice'
        ? <span className={ui.label} id={`${field.id}-label`}>{field.label}</span>
        : <label className={ui.label} htmlFor={field.id}>{field.label}{optional}</label>}
      {field.help && <span className={ui.hint}>{field.help}</span>}
      {field.kind === 'choice' ? (
        <Choices name={field.id} choices={field.choices} value={(value as string) ?? ''} onChange={onChange} invalid={!!errors[field.id]}
                 labelledBy={`${field.id}-label`} />
      ) : (
        <Input id={field.id} kind={field.kind} value={(value as string) ?? ''} onChange={onChange} invalid={!!errors[field.id]} />
      )}
      <FieldError text={errors[field.id]} />
    </div>
  );
}

function Summary({ data, onChange }: { data: Followup; onChange?: (step: number) => void }) {
  return (
    <div className={s.summary}>
      {data.sections.map((sec, i) => {
        const a = data.answers[sec.id] ?? {};
        const missing = data.missing.includes(sec.title);
        return (
          <section key={sec.id} className={s.summaryPart}>
            <div className={s.summaryHead}>
              <h3>{sec.title}</h3>
              {onChange && <button type="button" className={ui.link} onClick={() => onChange(i)}>Change</button>}
            </div>
            {missing ? <p className={s.notDone}>Not finished yet</p> : (
              <dl>
                {sec.fields.filter((f) => shown(f, a)).map((f) => (
                  <div key={f.id}><dt>{f.label}</dt><dd>{readable(f, a[f.id])}</dd></div>
                ))}
              </dl>
            )}
          </section>
        );
      })}
    </div>
  );
}

export default function DetailsPage() {
  const [data, setData] = useState<Followup | null>(null);
  const [draft, setDraft] = useState<Draft>({});
  const [step, setStep] = useState(0);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    apiJson<Followup>('/api/v2/me/followup').then((d) => {
      setData(d);
      // Saved answers win; the email the firm already has is only a starting value.
      const start: Draft = structuredClone(d.prefill ?? {});
      for (const [sec, vals] of Object.entries(d.answers)) start[sec] = { ...(start[sec] ?? {}), ...vals };
      setDraft(start);
      // Pick up where the client left off.
      const first = d.sections.findIndex((sec) => d.missing.includes(sec.title));
      setStep(first === -1 ? d.sections.length : first);
    }).catch((e: Error) => setMessage(e.message));
  }, []);

  const go = (n: number) => {
    setStep(n);
    setErrors({});
    setMessage(null);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  if (!data) {
    return <div className={`${ui.page} ${ui.narrow}`}>
      {message ? <p className={ui.error} role="alert">{message}</p> : <p className={ui.muted}>Loading…</p>}
    </div>;
  }

  const header = (lead: string) => (
    <header className={s.top}>
      <Link href="/client/dashboard" className={s.back}>← My case</Link>
      <h1 className={ui.h1}>A few more details</h1>
      <p className={ui.lead}>{lead}</p>
    </header>
  );

  if (!data.sent_at) {
    return <div className={`${ui.page} ${ui.narrow}`}>
      {header('Your law firm has not asked for more details yet. We will email you when they do.')}
    </div>;
  }

  if (data.submitted_at) {
    return (
      <div className={`${ui.page} ${ui.narrow}`}>
        {header('Thank you. Your law firm has your answers.')}
        <div className={`${ui.notice} ${s.done}`} role="status">
          <strong>Sent on {formatDate(data.submitted_at)}</strong>
          <span>If something changes or you made a mistake, tell your law firm in <Link href="/client/messages">Messages</Link>.</span>
        </div>
        <Summary data={data} />
      </div>
    );
  }

  const total = data.sections.length;
  const reviewing = step >= total;

  const save = async (sec: FollowupSection) => {
    setBusy(true);
    setErrors({});
    setMessage(null);
    try {
      const d = await apiJson<Followup>(`/api/v2/me/followup/${sec.id}`, {
        method: 'PUT', body: JSON.stringify({ answers: draft[sec.id] ?? {} }),
      });
      setData(d);
      setDraft((old) => ({ ...old, [sec.id]: structuredClone(d.answers[sec.id] ?? {}) }));
      go(step + 1);
    } catch (e) {
      setMessage(e instanceof Error ? e.message : 'Your answers were not saved. Please try again.');
      if (e instanceof ApiError) setErrors(e.fields);
    } finally {
      setBusy(false);
    }
  };

  const submit = async () => {
    setBusy(true);
    setMessage(null);
    try {
      setData(await apiJson<Followup>('/api/v2/me/followup/submit', { method: 'POST' }));
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } catch (e) {
      setMessage(e instanceof Error ? e.message : 'Your answers were not sent. Please try again.');
    } finally {
      setBusy(false);
    }
  };

  const progress = (
    <div className={s.progress} aria-hidden>
      {data.sections.map((sec, i) => (
        <span key={sec.id} className={i < step ? s.stepDone : i === step ? s.stepNow : ''} />
      ))}
    </div>
  );

  if (reviewing) {
    return (
      <div className={`${ui.page} ${ui.narrow}`}>
        {header('Please check your answers. Then send them to your law firm.')}
        {progress}
        <Summary data={data} onChange={go} />
        {message && <p className={ui.error} role="alert" style={{ marginTop: 16 }}>{message}</p>}
        <div className={s.actions}>
          <button type="button" className={`${ui.btn} ${ui.secondary}`} onClick={() => go(total - 1)} disabled={busy}>Back</button>
          <button type="button" className={`${ui.btn} ${ui.good}`} onClick={submit} disabled={busy || data.missing.length > 0}>
            {busy ? 'Sending…' : 'Send to my law firm'}
          </button>
        </div>
        <p className={`${ui.hint} ${s.after}`}>After sending, you cannot change your answers here. You can always write to your law firm in Messages.</p>
      </div>
    );
  }

  const sec = data.sections[step];
  const answers = draft[sec.id] ?? {};
  const setAnswer = (id: string, v: FollowupValue) => {
    setDraft((old) => ({ ...old, [sec.id]: { ...(old[sec.id] ?? {}), [id]: v } }));
    // The client changed this answer: stop showing its old problem.
    const before = answers[id];
    const changed = typeof v === 'string' ? [id]
      : Object.keys(v).filter((k) => (before as Obj | undefined)?.[k] !== v[k]).map((k) => `${id}.${k}`);
    setErrors((old) => Object.fromEntries(Object.entries(old).filter(([k]) => !changed.includes(k))));
  };

  return (
    <div className={`${ui.page} ${ui.narrow}`}>
      {header('Your law firm needs these for your forms. You can stop at any time: each step is saved.')}
      {progress}
      <form className={`${ui.card} ${s.card}`} onSubmit={(e) => { e.preventDefault(); save(sec); }} noValidate>
        <p className={s.stepLabel}>Step {step + 1} of {total}</p>
        <h2 className={s.stepTitle}>{sec.title}</h2>
        <p className={ui.muted} style={{ margin: '4px 0 0' }}>{sec.intro}</p>
        <div className={s.fields}>
          {sec.fields.filter((f) => shown(f, answers)).map((f) => (
            <Question key={f.id} field={f} value={answers[f.id]} onChange={(v) => setAnswer(f.id, v)} errors={errors} />
          ))}
        </div>
        {message && <p className={ui.error} role="alert" style={{ marginTop: 16 }}>{message}</p>}
        <div className={s.actions}>
          {step > 0
            ? <button type="button" className={`${ui.btn} ${ui.secondary}`} onClick={() => go(step - 1)} disabled={busy}>Back</button>
            : <span />}
          <button type="submit" className={`${ui.btn} ${ui.primary}`} disabled={busy}>
            {busy ? 'Saving…' : step === total - 1 ? 'Save and review' : 'Save and continue'}
          </button>
        </div>
      </form>
    </div>
  );
}
