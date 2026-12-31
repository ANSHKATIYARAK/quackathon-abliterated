export type Kind = "company" | "paper" | "package" | "currency" | "general";
export type Stance = "supports" | "contradicts" | "unclear";
export type Label = "supported" | "contradicted" | "no_proof";

export interface Claim {
  id: string;
  text: string;
  start: number;
  end: number;
  kind: Kind;
  facts: Record<string, string>;
}

export interface CallSummary {
  route_id: string;
  ok: boolean;
  status: number | null;
  attempts: number;
  latency_ms: number;
  fallback_for: string | null;
}

export interface Evidence {
  source: string;
  url: string;
  quote: string;
  stance: Stance;
  why: string;
  source_date: string | null;
  warnings: string[];
}

export interface Verdict {
  claim_id: string;
  label: Label;
  reason: string;
  evidence: Evidence[];
  conflict: boolean;
  calls: CallSummary[];
}

export interface CheckResult {
  id: string;
  text: string;
  status: "running" | "done" | "failed";
  claims: Claim[];
  verdicts: Verdict[];
  error: string | null;
}

export type EventType = "claims" | "call" | "verdict" | "done" | "error";

export interface ClaimsEventData {
  text: string;
  claims: Claim[];
}

export interface CallEventData {
  claim_id: string;
  call: CallSummary;
}

export interface VerdictEventData {
  verdict: Verdict;
}

export interface ErrorEventData {
  message: string;
}

export interface LiveCallEntry {
  key: string;
  claim_id: string;
  call: CallSummary;
}
