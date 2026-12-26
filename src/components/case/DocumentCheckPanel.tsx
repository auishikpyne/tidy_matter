'use client';

import { useState } from 'react';
import { apiJson, CaseDetail, CaseDocument } from '@/lib/api';
import { Badge } from '@/components/ui/status';
import ui from '@/components/ui/ui.module.css';

const TYPE_LABEL: Record<string, string> = {
  passport: 'Passport', green_card: 'Green card', birth_certificate: 'Birth certificate',
  marriage_certificate: 'Marriage certificate', divorce_or_death_record: 'Divorce, annulment or death record',
  name_change_record: 'Name change record', passport_photo: 'Passport-style photo',
  marriage_evidence: 'Marriage evidence', other: 'Other document',
};

const FIELD_LABEL: Record<string, string> = {
  surname: 'Surname', given_names: 'Given names', passport_number: 'Passport number', nationality: 'Nationality',
  date_of_birth: 'Date of birth', sex: 'Sex', place_of_birth: 'Place of birth', date_of_issue: 'Date of issue',
  date_of_expiry: 'Date of expiry', uscis_number: 'USCIS number (A-number)', category: 'Category',
  country_of_birth: 'Country of birth', resident_since: 'Resident since', card_expires: 'Card expires',
  full_name: 'Full name', father_name: "Father's name", mother_name: "Mother's name",
  registration_number: 'Registration number', husband_name: "Husband's name", wife_name: "Wife's name",
  date_of_marriage: 'Date of marriage', place_of_marriage: 'Place of marriage', date_ended: 'Date marriage ended',
  how_ended: 'How it ended', old_name: 'Old name', new_name: 'New name', date_of_change: 'Date of change',
};

const CONFIDENCE: Record<string, ['ok' | 'neutral' | 'warn', string]> = {
  high: ['ok', 'Two readings agree'],
  medium: ['ok', 'Two readings agree'],
  once: ['warn', 'Read once'],
  low: ['warn', 'Check this'],
};

function showValue(value: string | null): string {
  if (value === null) return '—';
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    const d = new Date(`${value}T00:00:00`);
    return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' }); // 3 May 2021: never ambiguous
  }
  return value;
}

/** Staff view of the automatic check on one document. Nothing here is accepted until a person verifies it. */
export default function DocumentCheckPanel({ doc, onChange, onError }: {
  doc: CaseDocument;
  onChange: (d: CaseDetail) => void;
  onError: (m: string) => void;
}) {
  const [busy, setBusy] = useState(false);
  const checkAgain = async () => {
    setBusy(true);
    try { onChange(await apiJson<CaseDetail>(`/api/v2/documents/${doc.id}/check-again`, { method: 'POST' })); }
    catch (e) { onError(e instanceof Error ? e.message : 'The check could not start. Please try again.'); }
    finally { setBusy(false); }
  };
  const again = (
    <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} disabled={busy} onClick={checkAgain}>
      {busy ? 'Starting…' : 'Check again'}
    </button>
  );
  if (doc.check_stuck) {
    return (
      <div className={ui.row} style={{ gap: 8, marginTop: 8 }}>
        <Badge tone="warn">The automatic check stopped before it finished</Badge>{again}
      </div>
    );
  }
  if (doc.check_status === 'pending') {
    return <p className={ui.hint} role="status" style={{ margin: '8px 0 0' }}>Automatic check running…</p>;
  }
  const r = doc.check_result;
  if (!r) return null;
  const [tone, label] = doc.check_status === 'failed'
    ? ['warn', 'Not checked: review by hand'] as const
    : doc.check_overall === 'has_blocking' ? ['bad', 'Problem found'] as const
      : doc.check_overall === 'has_warnings' ? ['warn', 'Check the notes'] as const
        : ['ok', 'No problems found'] as const;
  const order = Object.keys(FIELD_LABEL);
  const fields = Object.entries(r.fields).sort(([a], [b]) => order.indexOf(a) - order.indexOf(b));

  return (
    <div style={{ marginTop: 10, paddingTop: 10, borderTop: '1px solid #efece5' }}>
      <div className={ui.row} style={{ gap: 8 }}>
        <span className={`${ui.small} ${ui.muted}`}>Automatic check:</span>
        <Badge tone={tone}>{label}</Badge>
        {doc.check_status === 'failed' && again}
        {r.doc_type && <span className={`${ui.small} ${ui.muted}`}>Looks like: {TYPE_LABEL[r.doc_type] ?? r.doc_type}</span>}
      </div>

      {r.findings.length > 0 && (
        <ul className={ui.stackSm} style={{ listStyle: 'none', padding: 0, margin: '8px 0 0' }}>
          {r.findings.map((f) => (
            <li key={f.code} className={f.level === 'blocking' ? ui.error : ui.warning}>
              {f.note}
              {f.message && <span className={ui.small} style={{ display: 'block', marginTop: 2 }}>Client was told: &ldquo;{f.message}&rdquo;</span>}
            </li>
          ))}
        </ul>
      )}

      {fields.length > 0 && (
        <details style={{ marginTop: 8 }}>
          <summary className={ui.small} style={{ cursor: 'pointer', fontWeight: 600 }}>
            What was read ({fields.length} details, to verify)
          </summary>
          <div className={ui.tableWrap} style={{ marginTop: 6 }}>
            <table className={ui.table}>
              <thead>
                <tr><th>Detail</th><th>Value</th><th>As printed</th><th style={{ textAlign: 'right' }}>Reading</th></tr>
              </thead>
              <tbody>
                {fields.map(([name, f]) => {
                  const [ct, cl] = CONFIDENCE[f.confidence];
                  return (
                    <tr key={name}>
                      <td>{FIELD_LABEL[name] ?? name}</td>
                      <td style={{ fontWeight: 600 }}>{showValue(f.value)}</td>
                      <td className={ui.muted}>&ldquo;{f.text}&rdquo;{f.page > 1 ? ` (page ${f.page})` : ''}</td>
                      <td style={{ textAlign: 'right' }} title={f.why || undefined}><Badge tone={ct}>{cl}</Badge></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </div>
  );
}
