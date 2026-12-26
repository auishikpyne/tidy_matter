'use client';

import { apiFetch } from '@/lib/session';
import type { PersonRole } from '@/lib/caseTypes';

/** Call our API and return JSON. Throws an Error with a readable message on failure. */
/** An error from our API; `fields` says which answers to fix ({"home.city": "Please answer this."}). */
export class ApiError extends Error {
  constructor(message: string, public status: number, public fields: Record<string, string> = {}) {
    super(message);
  }
}

export async function apiJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !(init.body instanceof FormData) && !headers.has('content-type')) {
    headers.set('content-type', 'application/json');
  }
  let res: Response;
  try {
    res = await apiFetch(path, { ...init, headers });
  } catch {
    throw new Error('Could not reach Tidy Matter. Check your connection and try again.');
  }
  if (res.ok) return res.json() as Promise<T>;

  let message = `Something went wrong (${res.status}).`;
  let fields: Record<string, string> = {};
  try {
    const body = await res.json();
    if (typeof body.detail === 'string') message = body.detail;
    else if (body.detail && typeof body.detail.message === 'string') {
      message = body.detail.message;
      fields = body.detail.errors ?? {};
    }
    else if (Array.isArray(body.detail) && body.detail[0]?.msg) {
      // Validation errors: "Value error, That does not look like an email address."
      message = String(body.detail[0].msg).replace(/^Value error, /, '');
    } else if (typeof body.error === 'string') message = body.error;
  } catch {
    // keep the generic message
  }
  if (res.status === 401) message = 'Your session has ended. Please sign in again.';
  throw new ApiError(message, res.status, fields);
}

/** Download a file from our API (sent with the sign-in token) and save it under its own name. */
export async function apiDownload(path: string, fallbackName: string): Promise<void> {
  let res: Response;
  try {
    res = await apiFetch(path);
  } catch {
    throw new Error('Could not reach Tidy Matter. Check your connection and try again.');
  }
  if (!res.ok) {
    let message = `Something went wrong (${res.status}).`;
    try { const body = await res.json(); if (typeof body.detail === 'string') message = body.detail; } catch { /* generic */ }
    throw new Error(message);
  }
  const name = /filename="([^"]+)"/.exec(res.headers.get('content-disposition') ?? '')?.[1] ?? fallbackName;
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

// ---- Shapes returned by the API ----
export interface Person {
  id: string;
  role: PersonRole;
  full_name: string;
  email: string | null;
  has_portal_access: boolean;
  invited_at: string | null;
  unread_messages: number;          // client messages the firm has not opened
  submitted_at: string | null;      // when this client last sent documents
  followup_sent_at: string | null;          // follow-up questions sent to this client
  followup_submitted_at: string | null;     // ... and answered
}

export interface ChecklistItem {
  id: string;
  person_id: string;
  name: string;
  instructions: string | null;
  required: boolean;
  status: string;
  source_citation?: string | null;   // the law that asks for this document, if any
  source_url?: string | null;
}

export interface CaseDocument {
  id: string;
  person_id: string;
  checklist_item_id: string | null;
  original_filename: string;
  mime_type: string;
  size_bytes: number;
  review_status: string;
  review_note: string | null;
  reviewed_at: string | null;
  uploaded_at: string;
  check_status: 'pending' | 'done' | 'failed';
  check_stuck: boolean;        // the check was cut off: staff can start it again
  check_overall: 'looks_good' | 'has_warnings' | 'has_blocking' | null;
  check_result: DocumentCheck | null;
  checked_at: string | null;
}

/** What Agent 3 found. Fields are proposals: a person verifies them. */
export interface DocumentCheck {
  requested: string;
  doc_type: string | null;
  findings: { code: string; level: 'blocking' | 'warning'; message: string | null; note: string }[];
  fields: Record<string, { value: string | null; text: string; page: number; confidence: 'high' | 'medium' | 'once' | 'low'; why: string }>;
  ai_ok: boolean;
}

export interface GateDecision {
  gate: string;
  decision: 'approved' | 'returned';
  note: string | null;
  decided_at: string;
  decided_by: string | null;
}

export interface CaseDetail {
  case: { id: string; title: string; case_type: string; current_step: string; created_at: string };
  people: Person[];
  checklist: ChecklistItem[];
  documents: CaseDocument[];
  gates: GateDecision[];
  document_list_approved: boolean;
  intake: { complete: boolean; to_check: number };
  strategy: StrategyState;
  filing: FilingSummary;
  workflow: Workflow;
}

// ---- Workflow controller: where the case is and what is next (backend/verdikt/workflow.py) ----
export type Turn = 'client' | 'firm' | 'lawyer';
export interface NextAction {
  who: Turn;
  text: string;
  tab: 'people' | 'interview' | 'strategy' | 'documents' | 'forms' | 'filing';
}
export interface Workflow {
  step: string;
  label: string;
  steps: { id: string; label: string; state: 'done' | 'current' | 'todo' }[];
  next: NextAction;
}

// ---- Gate 3: final review and approval for filing ----
/** Is the case approved for filing, and does the approval still count (the package is unchanged)? */
export interface FilingSummary {
  decision: 'approved' | 'returned' | null;
  approved: boolean;
  valid: boolean;
  by?: string;
  at?: string;
}

export interface FilingLine {
  id: string;            // interview | strategy | documents | details | form_<id>
  label: string;
  ok: boolean;
  problems: string[];
  tab: 'interview' | 'strategy' | 'documents' | 'forms';
}

export interface Filing {
  lines: FilingLine[];
  ready: boolean;
  forms_listed: { form: string; left_blank: number; boxes_by_hand: number; to_add: string[]; left_to_fill: FormPartLeft[] }[];
  not_compared: string[];
  package_hash: string;
  approval: { decision: 'approved' | 'returned'; note: string | null; by: string; at: string; approved: boolean; valid: boolean } | null;
  is_lawyer: boolean;
  can_approve: boolean;
  can_withdraw: boolean;
}


// ---- Intake answers (Agent 1) ----
export interface IntakeFact {
  id: string;
  field: string;
  label: string;
  value: unknown;
  display: string;
  quote: string;
  reply: string | null;
  status: 'proposed' | 'verified' | 'rejected';
  verified_by: string | null;
  verified_at: string | null;
  by_firm: boolean;            // entered by the firm: `quote` is where they have it from, not the client's words
}

export interface IntakeField {
  field: string;
  label: string;
  kind: 'enum' | 'yesno' | 'date' | 'int' | 'money' | 'text' | 'country';
  needed: boolean;
  options: { value: string; label: string }[];
}

export interface IntakeSummary {
  status: 'not_started' | 'in_progress' | 'complete';
  flags: { code: string; label: string; tone: 'danger' | 'warning' | 'info' }[];
  questions: { id: string; label: string; state: 'answered' | 'waiting' | 'unclear'; facts: IntakeFact[]; fields: IntakeField[] }[];
  corrections: { id: string; full_name: string; body: string }[];        // the client corrected an earlier answer
  client_questions: { id: string; full_name: string; body: string }[];   // the firm has not written back yet
  to_verify: number;
  messages: {
    id: string; person_id: string; role: Person['role']; full_name: string;
    sender: 'assistant' | 'client'; question_id: string; body: string; outcome: string | null; created_at: string;
  }[];
}

// ---- Strategy (Agent 2) and the source library ----
export interface Passage {
  citation: string;
  ina: string | null;
  source: string;
  section: string;
  section_heading: string;
  num: string;
  heading: string;
  text: string;
  footnotes: string[];
  read_url: string;
  sha256: string;
}

export interface LegalSource {
  id: string;
  title: string;
  publisher: string;
  version: string;
  download_url: string;
  download_sha256: string;
  copied_on: string;
  read_note: string;
}

// ---- Legal research (its own section, not part of a case) ----
export interface ResearchSource {
  id: string;
  title: string;
  publisher: string | null;
  version: string;
  copied_on: string;
  file_name: string | null;
  kind: 'official' | 'firm';
  passages?: number;
  sections?: string[];           // the sections actually in the library
}

/** A passage exactly as stored: the text and citation are never written by AI. */
export interface ResearchPassage {
  id: number;
  citation: string;
  ina: string | null;
  section: string;
  section_heading: string;
  heading: string;
  lead_in: string | null;
  text: string;
  footnotes: string[];
  read_url: string | null;
  page: number | null;
  source: ResearchSource;
  found_by?: ('citation' | 'words' | 'meaning')[];
}

export interface ResearchResults {
  query: string;
  results: ResearchPassage[];
  citations_not_found: string[];
  checked: boolean | null;           // was relevance checked? null: a citation search, nothing to check
  library?: ResearchSource[];        // sent with "No source found": what was searched
}

/** One of the firm's own documents in the research library. */
export interface FirmDocument {
  id: string;
  title: string;
  file_name: string;
  size_bytes: number | null;
  added_on: string;
  added_by: string | null;
  passages: number;
}

export interface FirmDocuments {
  documents: FirmDocument[];
  can_manage: boolean;            // admins and attorneys add and remove; everyone on staff searches
  added?: { id: string; passages: number; pages_without_text: number[] };
}

export interface ResearchContext {
  passage: ResearchPassage;
  parents: ResearchPassage[];
  before: ResearchPassage | null;
  after: ResearchPassage | null;
}

export type Outcome = 'met' | 'not_met' | 'does_not_apply' | 'review' | 'unknown';

export interface RuleResult {
  rule_id: string;
  title: string;
  plain: string;
  key: boolean;
  outcome: Outcome;
  label: string;
  reason: string;
  missing: string[];
  missing_labels: string[];
  disagree: string[];
  disagree_labels: string[];
  facts_used: string[];
  unchecked_labels?: string[];
  sources: { citation: string; quote: string }[];
  fingerprint: string;
}

// ---- Documents the accepted strategy recommends (document rulebook) ----
export interface RecommendedDocument {
  id: string;
  role: Person['role'];
  name: string;
  instructions: string;
  why: string;
  need: 'needed' | 'if_applicable';
  required: boolean;
  citation: string | null;      // null: from the firm's standard list, not the law text
  quote: string | null;
  read_url: string | null;
  on_list: boolean;
}

export interface DocumentRecommendation {
  ready: boolean;
  documents: RecommendedDocument[];
  notes: { text: string; citation: string | null; quote: string | null; read_url: string | null }[];
}

export interface LegalBasis { citation: string; ina: string | null; why: string; quote: string; read_url: string; footnotes?: string[] }

export interface StrategySnapshot {
  id: string;
  created_at: string;
  path: { code: 'f2a_consular' | 'not_eligible' | 'need_more_info'; label: string; why: string; citations?: string[]; basis?: LegalBasis[];
          blocked_by: string[]; unknown: string[]; to_check: string[]; missing: string[] };
  results: RuleResult[];
  facts: { id: string; field: string; label: string; value: unknown; display: string; client_words: string | null; checked?: boolean;
           verified_by: string | null; verified_at: string | null }[];
  conflicts: string[];
  passages: Passage[];
  sources: LegalSource[];
  not_checked: { text: string; citations: string[] }[];
  summary: { kept: { text: string; rules: string[] }[]; written_by?: 'code'; skipped?: string };
}

export interface StrategyState {
  latest_id: string | null;
  path: string | null;
  created_at?: string;
  confirmed: boolean;
  rejected?: boolean;
  stale: boolean;
  stale_why?: 'answers' | 'rules' | null;
  confirmed_by: string | null;
  confirmed_at: string | null;
  decided_by?: string | null;
  decided_at?: string | null;
  note?: string | null;
}

export interface StrategyView {
  state: StrategyState;
  strategy: StrategySnapshot | null;
  blockers: string[];
  can_confirm: boolean;
  can_reject?: boolean;
  is_lawyer: boolean;
  rule_reviews: Record<string, string>;
}

export type ReviewState = 'approved' | 'needs_change' | 'review_again' | 'not_reviewed';

export interface RuleView {
  id: string;
  title: string;
  plain: string;
  key: boolean;
  facts: { field: string; label: string }[];
  sources: { citation: string; quote: string; passage: Passage }[];
  state: ReviewState;
  fingerprint: string;
  last: { decision: string; note: string | null; reviewed_by: string | null; reviewed_at: string; fingerprint: string } | null;
}

// ---- Cross-match (Agent 4): the same detail across record, answers and documents ----
export interface CrossMatchReading {
  value: string;
  source: string;     // "Case record", "Interview (not checked yet)", "Passport"
  file: string | null;  // the uploaded file, for a document
  sure: boolean;      // false: the document reading was not sure; never used to match or differ
}

export interface CrossMatchCheck {
  id: string;
  role: Person['role'];
  title: string;
  compare: 'name' | 'date' | 'value';
  result: 'matches' | 'check' | 'differs' | 'not_enough';
  message: string;
  readings: CrossMatchReading[];
  values_hash: string;          // fingerprint of the values shown; a lawyer's note counts only for these
  needs_review: boolean;        // differs, an extra name part, or an unsure reading
  review: { id: string; note: string; by: string; at: string } | null;
}

export interface CrossMatch {
  checks: CrossMatchCheck[];
  counts: Record<CrossMatchCheck['result'] | 'to_look_at', number>;
  can_review?: boolean;         // an attorney or admin may mark a detail as looked at
}

// ---------- client portal ----------

export interface MyItem {
  id: string;
  person_id: string;      // the client, or family on the case the client uploads for
  person_name: string;
  person_role: string;
  name: string;
  instructions: string | null;
  required: boolean;
  status: string;
}

export interface MyDocument {
  id: string;
  checklist_item_id: string | null;
  original_filename: string;
  review_status: 'pending' | 'verified' | 'rejected';
  review_note: string | null;
  uploaded_at: string;
  submitted_at: string | null;      // null: on the client's side only, not sent to the firm yet
  checking: boolean;
  check_messages: { level: 'blocking' | 'warning'; message: string }[];
}

export interface MyNotice { id: string; kind: 'list_sent' | 'all_accepted' | 'documents_submitted' | 'followup_sent'; created_at: string }

export interface MyCase {
  firm_name: string;
  case: { title: string; current_step: string };
  person: { id: string; role: string; full_name: string };
  intake_complete: boolean;
  document_list_ready: boolean;
  checklist: MyItem[];
  documents: MyDocument[];
  submit: { new_files: number; missing: string[]; can_submit: boolean; last_submitted_at: string | null };
  notices: MyNotice[];
  unread_messages: number;
  followup: { sent_at: string | null; submitted_at: string | null };
}

// ---------- follow-up questions (what only the client knows) ----------

export interface Choice { value: string; label: string }
export interface FollowupPart {
  id: string; label: string; kind: string; required: boolean; maxlen: number | null; choices: Choice[]; help: string | null;
}
export interface FollowupField {
  id: string; label: string; kind: string; required: boolean; help: string | null; choices: Choice[];
  show_if: { field: string; value: string } | null;
  parts: FollowupPart[];          // for an object answer: an address, a job, a parent, a name
}
export interface FollowupSection { id: string; title: string; intro: string; fields: FollowupField[] }
export type FollowupValue = string | Record<string, string>;
export interface Followup {
  sent_at: string | null;
  submitted_at: string | null;
  sections: FollowupSection[];
  answers: Record<string, Record<string, FollowupValue>>;    // section id -> field id -> answer
  missing: string[];                                         // titles of the steps not finished
  prefill?: Record<string, Record<string, FollowupValue>>;   // starting values, e.g. the email the firm has
}

// ---------- messages ----------

export interface Message {
  id: string;
  sender: 'client' | 'firm';
  sender_name: string;
  body: string;
  created_at: string;
  read_at: string | null;
}

export interface MessageThread {
  person_id: string;
  messages: Message[];
  firm_name?: string;      // client side
  can_sign_in?: boolean;   // firm side: false until the client is invited
}

// ---------- forms (Agent 5) ----------

export type AnswerState = 'confirmed' | 'suggested' | 'differs' | 'missing';

export interface FormQuestion {
  key: string;
  part: string;
  item: string;
  label: string;
  kind: 'text' | 'date' | 'choice' | 'number' | 'a_number' | 'state' | 'phone' | 'email';
  choices: { value: string; label: string }[];
  optional: boolean;
  ask: 'client' | 'firm';
  comes_from: string[];        // e.g. ['the green card'], when no answer yet
  note: string | null;
  fixed: boolean;
  state: AnswerState;
  value: string | null;        // standard form: dates as yyyy-mm-dd, choices by value
  shown: string;               // how the value reads
  source: string | null;
  by?: string | null;
  at?: string | null;
  sources_differ?: boolean;    // confirmed, but a source says something else: look again
  problem: string | null;      // why this value cannot be printed on the form
  elsewhere?: { form: string; item: string; value: string; shown: string };   // the same fact reads differently there
  candidates: { value: string; source: string; shown: string }[];
}

/** Boxes on the official form that are not filled for the lawyer, in the form's own words. */
export interface FormPartLeft {
  part: string;
  title: string;
  boxes: number;
  items: { item: string; text: string; boxes: number }[];
}

export interface PreparedForm {
  id: string;
  name: string;
  edition: string;
  not_ready: string | null;
  questions: FormQuestion[];
  counts: Partial<Record<AnswerState, number>>;
  by_hand: string[];           // what the lawyer must add to the PDF by hand
  left_to_fill: FormPartLeft[];
}
