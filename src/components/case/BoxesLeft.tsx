import { FormPartLeft } from '@/lib/api';
import ui from '@/components/ui/ui.module.css';

/** The boxes nobody fills for the lawyer, by part and item, in the official form's own words. Closed until asked for. */
export default function BoxesLeft({ form, parts }: { form: string; parts: FormPartLeft[] }) {
  const total = parts.reduce((n, p) => n + p.boxes, 0);
  if (!total) return null;
  return (
    <details style={{ marginTop: 14 }}>
      <summary style={{ cursor: 'pointer', fontWeight: 600 }}>
        {form}: {total} box{total === 1 ? '' : 'es'} to complete or leave blank yourself
      </summary>
      <p className={ui.hint} style={{ margin: '8px 0 0' }}>Many do not apply to every case. The words are the form&rsquo;s own.</p>
      {parts.map((p) => (
        <details key={p.part || p.title} style={{ marginTop: 8, paddingLeft: 12 }}>
          <summary style={{ cursor: 'pointer' }}>
            {p.part ? `${p.part}. ${p.title}` : p.title} <span className={ui.hint}>({p.boxes})</span>
          </summary>
          <ul style={{ margin: '6px 0 0', paddingLeft: 18, lineHeight: 1.6 }} className={ui.muted}>
            {p.items.map((i) => (
              <li key={i.item || 'none'}>{i.item && <strong>{i.item}. </strong>}{i.text}</li>
            ))}
          </ul>
        </details>
      ))}
    </details>
  );
}
