'use client';

import { useState } from 'react';
import { apiJson, CaseDetail } from '@/lib/api';
import { roleTitle } from '@/lib/caseTypes';
import ui from '@/components/ui/ui.module.css';

/** Ask for one more document from a person on the case. */
export default function AddItemForm({ detail, onChange }: { detail: CaseDetail; onChange: (d: CaseDetail) => void }) {
  const [open, setOpen] = useState(false);
  const [personId, setPersonId] = useState(detail.people.find((p) => p.role === 'beneficiary')?.id ?? '');
  const [name, setName] = useState('');
  const [instructions, setInstructions] = useState('');
  const [required, setRequired] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!open) {
    return (
      <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} onClick={() => setOpen(true)}>
        Add a document request
      </button>
    );
  }

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const next = await apiJson<CaseDetail>(`/api/v2/cases/${detail.case.id}/checklist`, {
        method: 'POST',
        body: JSON.stringify({ person_id: personId, name, instructions: instructions || null, required }),
      });
      onChange(next);
      setName('');
      setInstructions('');
      setOpen(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not add the request.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={submit} className={`${ui.card} ${ui.stack}`} style={{ background: '#faf9f5' }}>
      <h3 className={ui.h3}>New document request</h3>
      {error && <p className={ui.error} role="alert">{error}</p>}
      <div className={ui.grid2}>
        <div className={ui.field}>
          <label className={ui.label} htmlFor="item-person">From</label>
          <select id="item-person" className={ui.select} value={personId} onChange={(e) => setPersonId(e.target.value)}>
            {detail.people.map((p) => (
              <option key={p.id} value={p.id}>{p.full_name} ({roleTitle(p.role)})</option>
            ))}
          </select>
        </div>
        <div className={ui.field}>
          <label className={ui.label} htmlFor="item-name">Document</label>
          <input id="item-name" className={ui.input} required value={name} onChange={(e) => setName(e.target.value)}
                 placeholder="e.g. Police certificate" />
        </div>
      </div>
      <div className={ui.field}>
        <label className={ui.label} htmlFor="item-instructions">Instructions for the client <span className={ui.hint}>(optional)</span></label>
        <textarea id="item-instructions" className={ui.textarea} value={instructions} onChange={(e) => setInstructions(e.target.value)} />
      </div>
      <label className={ui.checkbox}>
        <input type="checkbox" checked={required} onChange={(e) => setRequired(e.target.checked)} />
        Required
      </label>
      <div className={ui.row}>
        <button type="submit" className={`${ui.btn} ${ui.primary} ${ui.sm}`} disabled={saving}>{saving ? 'Adding…' : 'Add request'}</button>
        <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.sm}`} onClick={() => setOpen(false)}>Cancel</button>
      </div>
    </form>
  );
}
