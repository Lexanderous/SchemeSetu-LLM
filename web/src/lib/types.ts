export type Lang = "en" | "hi" | "bn" | "ta" | "te";
export type Group = "eligible" | "needs_info" | "not_eligible";
export type Outcome = "passed" | "failed" | "unknown";
export type Fact = string | number | boolean;
export type Facts = Record<string, Fact>;

export interface User {
  id: string;
  email: string | null;
  name: string;
  role: "citizen" | "reviewer" | "admin";
  is_guest: boolean;
  language: Lang;
}

export interface Question {
  field: string;
  text: string;
  type: "int" | "float" | "bool" | "enum";
  values: string[];
  unit: string | null;
  expected_gain: number;
  undecided_schemes: number;
}

export interface Profile {
  facts: Facts;
  provenance: Record<string, { source: "user" | "interview" | "document"; at: string; reference: string | null }>;
  completion: { known: number; total: number; missing: string[] };
  next_question: Question | null;
}

export interface Condition {
  field: string;
  op: string;
  expected: Fact | Fact[];
  observed: Fact | null;
  negated: boolean;
  outcome: Outcome;
  needed: boolean;
  section: string;
  quote: string;
}

export interface SourceRef {
  title: string;
  url: string;
  publisher: string;
  published_on: string | null;
  checked: "full" | "extract" | "unchecked";
}

export interface Result {
  scheme_id: string;
  name: string;
  summary: string;
  level: "central" | "state";
  state: string | null;
  department: string;
  categories: string[];
  group: Group;
  score: number;
  factors: Record<string, number>;
  matched_categories: { category: string; because: string }[];
  conditions: Condition[];
  progress: number;
  missing_fields: string[];
  later_age: number | null;
  documents: { kind: string; label: string; have: boolean }[];
  cautions: string[];
  is_new: boolean;
  needs_human_check: boolean;
  last_verified_on: string;
  source: SourceRef;
  rule_digest: string;
  certificate: Record<string, unknown>;
  alternatives: { scheme_id: string; name: string; group: Group; shared: string[] }[];
  trace?: Trace;
}

export interface Recommendations {
  results: Result[];
  counts: Record<Group, number>;
  weights: Record<string, number>;
  facts_used: string[];
  analytics: {
    groups: Record<Group, number>;
    missing_fields: { field: string; schemes: number }[];
    failed_fields: { field: string; schemes: number }[];
    categories: { category: string; schemes: number }[];
    documents: { have: number; needed: number };
  };
}

export interface Trace {
  type: "condition" | "all" | "any" | "not";
  status: "true" | "false" | "unknown";
  field: string | null;
  op: string | null;
  expected: Fact | Fact[] | null;
  observed: Fact | null;
  section: string | null;
  quote: string | null;
  children: Trace[];
}

export interface SchemeCard {
  scheme_id: string;
  name: string;
  summary: string;
  level: "central" | "state";
  state: string | null;
  status: "active" | "superseded" | "inactive";
  superseded_by: string | null;
  status_note: string | null;
  department: string;
  categories: string[];
  last_verified_on: string;
  needs_human_check: boolean;
  limits: { min_age: number | null; max_age: number | null; max_income: number | null; gender: string | null };
  conditions: number;
  sources: number;
  is_new: boolean;
  match?: string | null;
}

export interface SchemeDetail extends Omit<SchemeCard, "sources" | "conditions"> {
  benefits: string[];
  eligibility: string[];
  exclusions: string[];
  cautions: string[];
  documents: string[];
  document_labels: Record<string, string>;
  steps: string[];
  portal: string | null;
  apply_url: string | null;
  sources: SourceRef[];
  rule_digest: string | null;
  revision: number;
  blank_conditions: Condition[];
  evaluation: (Result & { trace: Trace }) | null;
  related: SchemeCard[];
  documents_in_kb: KBSource[];
}

export interface KBSource {
  id: number;
  key: string;
  version: number;
  scheme_id: string | null;
  title: string;
  source_type: string;
  publisher: string;
  url: string | null;
  state: string | null;
  language: string;
  reliability: "official" | "summary" | "unverified";
  status: "current" | "outdated" | "draft";
  last_verified_on: string | null;
  parser: string;
  pages: number;
  chunks: number;
}

export interface Citation {
  n: number;
  chunk_id: number;
  scheme_id: string | null;
  section: string;
  heading: string;
  page: number | null;
  text: string;
  source: Pick<KBSource, "id" | "title" | "url" | "publisher" | "status" | "reliability" | "version" | "last_verified_on">;
}

export interface MessageMeta {
  provenance: "retrieved" | "generated" | "none";
  supported: boolean;
  language: Lang;
  scheme_ids: string[];
  discovery?: boolean;
  verdicts: Pick<Result, "scheme_id" | "name" | "group" | "summary" | "missing_fields" | "conditions">[];
  citations: Citation[];
  conflicts: { scheme_id: string; field: string; values: Fact[] }[];
  status_notes: { scheme_id: string; note: string; successor: string | null }[];
  removed_sentences: number;
  follow_ups: { intent: string; scheme_id: string }[];
  proposed_facts: Facts;
  technical: {
    query: string;
    query_language: string;
    concepts: string[];
    engine: Record<string, string>;
    model: string | null;
    timings_ms: Record<string, number>;
    total_ms: number;
    candidates: { chunk_id: number; scheme_id: string | null; section: string; score: number; ranks: Record<string, number> }[];
  };
}

export interface Message {
  id: number | string;
  role: "user" | "assistant";
  content: string;
  meta: MessageMeta | null;
}

export interface DocField {
  field: string;
  value: Fact;
  raw: string;
  confidence: number;
  warning: string | null;
}

export interface UserDocument {
  id: string;
  file_name: string;
  mime: string;
  size: number;
  status: "queued" | "processing" | "needs_review" | "confirmed" | "failed";
  doc_type: string | null;
  engine: string | null;
  pages: number;
  extraction: { fields: DocField[]; missing: string[]; quality: number; facts: Facts; confirmed?: Record<string, Fact> } | null;
  error: string | null;
  expiry: { on: string; days: number; state: "ok" | "soon" | "expired" } | null;
  delete_after: string;
  created_at: string;
}

export interface Reminder {
  id: number | null;
  application_id: string | null;
  document_id?: string;
  doc_type?: string | null;
  title: string;
  due_on: string;
  done: boolean;
  urgency: "overdue" | "soon" | "later";
  kind?: string;
}

export interface Application {
  id: string;
  scheme_id: string;
  status: string;
  reference: string | null;
  created_at: string;
  updated_at: string;
  events: { id: number; kind: "status" | "note" | "document"; status: string | null; note: string | null; at: string }[];
  checklist: { id: number; kind: string; label: string; done: boolean; document_id: string | null }[];
  reminders: Reminder[];
}

export interface CatalogMeta {
  categories: string[];
  document_kinds: Record<string, string>;
  states: { id: string; schemes: number }[];
  stats: { active: number; central: number; states: Record<string, number>; categories: Record<string, number>; needs_human_check: number };
  engine: { embedder: string; reranker: string; llm: string | null; ocr: string | null; demo: boolean };
}
