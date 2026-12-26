'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { apiJson, NextAction } from '@/lib/api';
import { Badge, formatDate, stepLabel, TURN } from '@/components/ui/status';
import ui from '@/components/ui/ui.module.css';

interface CaseRow {
  id: string;
  title: string;
  current_step: string;
  created_at: string;
  people: { role: string; full_name: string; has_portal_access: boolean }[];
  documents_to_review: number;
  items_outstanding: number;
  ready_to_file: boolean;   // approved for filing, and the package is unchanged since
  next: NextAction;         // from the workflow controller: whose turn it is and what to do
}

// The firm's case list, straight from the database.
export default function CasesPage() {
  const router = useRouter();
  const [cases, setCases] = useState<CaseRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiJson<{ cases: CaseRow[] }>('/api/v2/cases')
      .then((data) => setCases(data.cases))
      .catch((e: Error) => setError(e.message));
  }, []);

  const toReview = cases?.reduce((n, c) => n + c.documents_to_review, 0) ?? 0;
  const waiting = cases?.filter((c) => c.items_outstanding > 0).length ?? 0;

  return (
    <div className={ui.page}>
      <div className={ui.pageHeader}>
        <div>
          <h1 className={ui.h1}>Cases</h1>
        </div>
        <Link href="/firm/cases/new" className={`${ui.btn} ${ui.primary}`}>New case</Link>
      </div>

      {error && <p className={ui.error} role="alert">{error}</p>}

      {(toReview > 0 || waiting > 0) && (
        <div className={ui.row} style={{ marginBottom: 16 }}>
          {toReview > 0 && <Badge tone="info">{toReview} document{toReview === 1 ? '' : 's'} to review</Badge>}
          {waiting > 0 && <Badge tone="warn">{waiting} case{waiting === 1 ? '' : 's'} waiting on clients</Badge>}
        </div>
      )}

      <div className={ui.tableWrap}>
        <table className={ui.table}>
          <thead>
            <tr>
              <th>Case</th>
              <th>People</th>
              <th>Stage</th>
              <th>Needs attention</th>
              <th>Opened</th>
            </tr>
          </thead>
          <tbody>
            {cases === null && !error && (
              <tr><td colSpan={5} className={ui.empty}>Loading cases…</td></tr>
            )}
            {cases?.length === 0 && (
              <tr>
                <td colSpan={5} className={ui.empty}>
                  No cases yet. <Link href="/firm/cases/new">Open your first case</Link>.
                </td>
              </tr>
            )}
            {cases?.map((c) => (
              <tr key={c.id} className={ui.rowLink} onClick={() => router.push(`/firm/cases/${c.id}`)}>
                <td>
                  <Link href={`/firm/cases/${c.id}`} style={{ color: 'inherit', fontWeight: 600, textDecoration: 'none' }}>
                    {c.title}
                  </Link>
                </td>
                <td className={ui.muted}>
                  {c.people.map((p) => p.full_name).join(' · ')}
                </td>
                <td>
                  <Badge tone={c.ready_to_file ? 'ok' : 'neutral'}>{stepLabel(c.current_step)}</Badge>
                  <div className={ui.hint} style={{ marginTop: 4 }} title={c.next.text}>{TURN[c.next.who]}</div>
                </td>
                <td>
                  <div className={ui.row}>
                    {c.documents_to_review > 0 && <Badge tone="info">{c.documents_to_review} to review</Badge>}
                    {c.items_outstanding > 0 && <Badge tone="warn">{c.items_outstanding} awaited</Badge>}
                    {c.documents_to_review === 0 && c.items_outstanding === 0 && <span className={ui.muted}>None</span>}
                  </div>
                </td>
                <td className={ui.muted}>{formatDate(c.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
