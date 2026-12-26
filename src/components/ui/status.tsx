import ui from './ui.module.css';

// One place that turns database statuses into words people understand.

// The workflow controller's steps (backend/verdikt/workflow.py), in order.
const STEP_LABELS: Record<string, string> = {
  intake: 'Interview',
  strategy_review: 'Strategy',
  document_list_review: 'Document list',
  document_collection: 'Collecting documents',
  document_review: 'Reviewing documents',
  form_prep: 'Preparing forms',
  final_review: 'Final review',
  ready_to_file: 'Ready to file',
};

/** Whose turn it is, in plain words. */
export const TURN: Record<string, string> = { client: "Client's turn", firm: "Firm's turn", lawyer: "Attorney's turn" };

export function stepLabel(step: string): string {
  return STEP_LABELS[step] ?? step;
}

type Tone = 'neutral' | 'info' | 'ok' | 'warn' | 'bad';
const TONE_CLASS: Record<Tone, string> = {
  neutral: ui.badgeNeutral,
  info: ui.badgeInfo,
  ok: ui.badgeOk,
  warn: ui.badgeWarn,
  bad: ui.badgeBad,
};

export function Badge({ tone, children }: { tone: Tone; children: React.ReactNode }) {
  return <span className={`${ui.badge} ${TONE_CLASS[tone]}`}>{children}</span>;
}

// For staff
const ITEM_STAFF: Record<string, [Tone, string]> = {
  requested: ['neutral', 'Waiting for client'],
  uploaded: ['info', 'To review'],
  accepted: ['ok', 'Accepted'],
  rejected: ['bad', 'Sent back to client'],
  waived: ['neutral', 'Removed'],
};

// For clients: plain words about what they need to do
const ITEM_CLIENT: Record<string, [Tone, string]> = {
  requested: ['warn', 'Needed'],
  uploaded: ['info', 'Sent, being checked'],
  accepted: ['ok', 'Accepted'],
  rejected: ['bad', 'Please upload again'],
  waived: ['neutral', 'Not needed'],
};

export function ItemStatus({ status, audience }: { status: string; audience: 'staff' | 'client' }) {
  const [tone, label] = (audience === 'staff' ? ITEM_STAFF : ITEM_CLIENT)[status] ?? ['neutral', status];
  return <Badge tone={tone}>{label}</Badge>;
}

const REVIEW: Record<string, [Tone, string]> = {
  pending: ['info', 'Not reviewed'],
  verified: ['ok', 'Verified'],
  flagged: ['warn', 'Flagged'],
  needs_review: ['warn', 'Needs a closer look'],
  rejected: ['bad', 'Rejected'],
};

export function ReviewStatus({ status }: { status: string }) {
  const [tone, label] = REVIEW[status] ?? ['neutral', status];
  return <Badge tone={tone}>{label}</Badge>;
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return '';
  return new Date(value).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
}

export function formatSize(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
