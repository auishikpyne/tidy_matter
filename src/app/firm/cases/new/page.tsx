'use client';

import { useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { apiJson, CaseDetail } from '@/lib/api';
import ui from '@/components/ui/ui.module.css';

interface PersonForm {
  full_name: string;
  email: string;
}

function PersonFields({ title, value, onChange, idPrefix }: {
  title: string;
  value: PersonForm;
  onChange: (v: PersonForm) => void;
  idPrefix: string;
}) {
  return (
    <fieldset className={ui.card} style={{ margin: 0 }}>
      <legend className={ui.h3} style={{ padding: '0 6px' }}>{title}</legend>
      <div className={ui.stack}>
        <div className={ui.field}>
          <label className={ui.label} htmlFor={`${idPrefix}-name`}>Full legal name</label>
          <input id={`${idPrefix}-name`} className={ui.input} required value={value.full_name}
                 onChange={(e) => onChange({ ...value, full_name: e.target.value })} />
        </div>
        <div className={ui.field}>
          <label className={ui.label} htmlFor={`${idPrefix}-email`}>Email</label>
          <input id={`${idPrefix}-email`} className={ui.input} type="email" inputMode="email" value={value.email}
                 onChange={(e) => onChange({ ...value, email: e.target.value })} />
        </div>
      </div>
    </fieldset>
  );
}

export default function NewCasePage() {
  const router = useRouter();
  const [petitioner, setPetitioner] = useState<PersonForm>({ full_name: '', email: '' });
  const [beneficiary, setBeneficiary] = useState<PersonForm>({ full_name: '', email: '' });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const created = await apiJson<CaseDetail>('/api/v2/cases', {
        method: 'POST',
        body: JSON.stringify({
          petitioner: { full_name: petitioner.full_name, email: petitioner.email || null },
          beneficiary: { full_name: beneficiary.full_name, email: beneficiary.email || null },
        }),
      });
      router.push(`/firm/cases/${created.case.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'The case could not be created.');
      setSaving(false);
    }
  };

  return (
    <div className={`${ui.page} ${ui.narrow}`}>
      <div className={ui.pageHeader}>
        <div>
          <p className={ui.eyebrow}><Link href="/firm/dashboard" style={{ color: 'inherit' }}>&larr; Cases</Link></p>
          <h1 className={ui.h1}>Open a new case</h1>
        </div>
      </div>

      <form onSubmit={submit} className={ui.stack}>
        {error && <p className={ui.error} role="alert">{error}</p>}
        <PersonFields idPrefix="pet" title="Petitioner"
                      value={petitioner} onChange={setPetitioner} />
        <PersonFields idPrefix="ben" title="Beneficiary"
                      value={beneficiary} onChange={setBeneficiary} />
        <div className={ui.row}>
          <button type="submit" className={`${ui.btn} ${ui.primary}`} disabled={saving}>
            {saving ? 'Creating…' : 'Create case'}
          </button>
          <Link href="/firm/dashboard" className={`${ui.btn} ${ui.secondary}`}>Cancel</Link>
        </div>
      </form>
    </div>
  );
}
