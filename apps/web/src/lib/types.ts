// Shapes of the API responses (see apps/web/fixtures, generated from the live API by tests/test_phase6_contract.py).

export type Status = "ok" | "stale" | "missing" | "conflicting" | "estimated" | "quarantined";

/** Every number from the API arrives wrapped like this (E2). `value` is a decimal string, never a float. */
export interface Measured<T = string> {
  value: T | null;
  status: Status;
  as_of: string;
  sources: string[];
  notes: string[];
}

export type M = Measured<string>;

export interface AssetInfo {
  id: number; name: string; asset_class: string; country: string; currency: string;
  theme: string | null; fund_category: string | null;
}
export interface Holding {
  position: { asset: AssetInfo; units: string };
  units: M; price: M; value_inr: M; cost_inr: M; unrealised_inr: M; unrealised_pct: M;
}
export interface Slice { key: string; value_inr: M; weight: M }
export interface Portfolio {
  dataset: string; as_of: string; fx_rate_type: string | null;
  totals: { holdings: number; value_inr: M; cost_inr: M; unrealised_inr: M; unrealised_pct: M; unvalued: string[] };
  invested_inr: M;
  returns: { measure: string; result: M; why: string }[];
  allocation: Record<string, Slice[]>;
  concentration: { top_n: number; top_n_weight: M; hhi: M };
  holdings: Holding[];
  realised: { proceeds_inr: M; cost_inr: M; gain_inr: M };
  income: Record<string, M>;
  fx_attribution: { asset: string; attribution: { local_return: M; fx_return: M; interaction: M; inr_return: M } }[];
  stats: { asset: AssetInfo; volatility: M; drawdown: { depth: M; current_depth: M; recovery_days: number | null } }[];
  look_through: { exposure: Record<string, M>; without_data: string[] };
  picks: {
    comparison: { index: string; purchases: number; left_out: number; since: string | null; cost: M; value: M; index_value: M; picks_return: M; index_return: M; difference: M };
    chips: { names: string[]; share: M; group_return: M; rest_return: M };
    deposits: { deposits: number; unrated: number; sent_inr: M; tax_inr: M; tax_share: M; margin_inr: M; margin_share: M };
  };
}

export interface Alert {
  key: string; level: string; what: string; when: string; classification: string; evidence: string[];
  responses: string[]; if_nothing: string; watch: string; assets: string[];
}
export interface Scenario { id: string; label: string; description: string; note: string; total_inr: M; total_pct: M; per_holding: [string, M][] }
export interface Risk {
  dataset: string; day: string;
  level: { level: string; available: number; total: number; drivers: string[]; missing: string[]; small: string[] };
  confidence: { level: string; coverage: string; freshness: string; agreement: string; reasons: string[] };
  signals: { id: string; kind: string; scope: string; subject: string; level: string | null; value: M }[];
  scenarios: Scenario[];
  alerts: Alert[];
}

export interface Line {
  subject: string; action: string; amount_inr: string; reasons: string[]; risks: string[]; evidence_ids: string[];
  invalidation_conditions: string[]; assumptions: string[]; data_freshness: string; confidence: string;
}
export interface Recommendation {
  period: string; review_date: string; dataset: string; label: string; personalised: boolean; risk_level: string;
  overall_action: string; budget_inr: string; confidence: string; confidence_reasons: string[];
  envelope: { opening_budget_inr: string; committed_sip_inr: string; new_allocations_inr: string; reserve_transfers_inr: string; unallocated_inr: string };
  lines: Line[]; warnings: string[]; missing: string[]; assumptions: string[]; sources: string[];
  scenarios: { id: string; label: string; note: string; status: string; total_inr: string; total_pct: string }[];
  human_approval_required: boolean;
}
export interface Decision {
  id: number; recommendation_id: number; line_id: number | null; period: string; subject: string | null;
  action: string | null; recommended_inr: M | null; decision: string; reason: string; modified_inr: M | null; decided_at: string;
}
export interface Explanation { text: string; note: string; model: string; written_at: string; current: boolean }
export interface Review {
  dataset: string; stored: boolean; id: number | null; line_ids: number[]; decisions: Decision[];
  blockers: { what: string; fix: string; page: string | null }[]; recommendation: Recommendation;
  explanation: Explanation | null;
}
export interface Decisions { dataset: string; items: Decision[] }
export interface Fact { label: string; value: M }
export interface EvidenceSet { dataset: string; items: Record<string, { title: string; notes: string[]; facts: Fact[] }> }
export interface Plan {
  dataset: string;
  budgets: { effective_from: string; amount: M }[];
  sips: { asset: string; platform: string; day_of_month: string; status: string; start_date: string; amount: M }[];
  reserves: { name: string; kind: string; available: M; blocked: M; target: M }[];
  ips: { version: number; approved_at: string; note: string | null; rules: Record<string, string>; facts: Fact[] } | null;
  context: { field: string; certainty: string; value: M | null; text: string }[];
}
export interface Research {
  dataset: string;
  ipos: { ref: string; board: string; status: string; research_class: string; min_lot: M; facts: Record<string, string>; missing_facts: string[] }[];
  news: { id: number; published_at: string; title: string; sources: string[]; url: string }[];
  claims: { id: number; subject: string; claim: string; evidence_kind: string; evidence_id: number; recorded_at: string }[];
}
export interface Jobs {
  dataset: string;
  items: { id: number; job: string; scheduled_for: string; finished_at: string | null; status: string; note: string }[];
}

export interface Txn {
  id: number; trade_date: string; type: string; asset: string | null; account: string; currency: string;
  quantity: M; price: M; fees: M; net_cash_inr: M; fx_rate: M; fx_rate_type: string | null; corrects_id: number | null;
}
export interface Transactions { dataset: string; total: number; limit: number; offset: number; items: Txn[] }
export interface ImportBatch {
  id: number; source_kind: string; file_name: string; status: string; received_at: string;
  rows: { new: number; duplicate: number; ambiguous: number; rejected: number };
}
export interface ImportRow {
  row_no: number; status: string; reason: string | null; date: string | null; type: string; asset: string | null;
  quantity: M | null; price: M | null; net_cash_inr: M | null; raw: string | null;
}
export interface ImportDetail {
  dataset: string; id: number; file_name: string; source_kind: string; status: string; new: number;
  can_commit: boolean; blocking: string[]; warnings: string[]; rows: ImportRow[];
}
export interface SpendMonth {
  month: string; accounts: string[]; without: string[]; money_in: M; spent: M; not_spent: M; categories: Record<string, M>;
  income: M; unsorted: M; saved: M; savings_rate: M;
}
export interface SpendAccount { key: string; name: string; card: boolean }
export interface InvestmentLine {
  state: "IN_LEDGER" | "WAITING" | "NOT_IN_LEDGER" | "NO_PAYMENT"; day: string; account: string | null; platform: string | null;
  amount: M; asset: string | null; bought_on: string | null;
}
export interface Spending {
  investments: { lines: InvestmentLine[]; problems: number; unread: string[]; unchecked: number };
  dataset: string; accounts: SpendAccount[]; choices: string[]; kinds: string[]; categories: string[]; months: SpendMonth[];
  average_spent: M; average_months: number; average_income: M; savings_rate: M; income_months: number;
}
export interface SpendPerson { payee: string; category: string; payments: number; total: M }
export interface SpendPreview {
  account: string; rows: number; notes: string[];
  months: { month: string; first_day: string; last_day: string; rows: number; skipped: string | null; replaces: boolean; money_in: M; spent: M; not_spent: M; uncategorised: M; income: M; unsorted: M }[];
  payees: SpendPerson[]; payers: SpendPerson[];
}
export interface Imports { dataset: string; items: ImportBatch[] }

export interface Source {
  id: string; name: string; state: string; enabled: boolean; consented: boolean; freshness: string | null;
  freshness_note: string | null; latest_valid_at: string | null; last_success_at: string | null;
  last_failure_at: string | null; calls_today: number; daily_quota: number | null; pending_quarantine: number;
}
export interface Health {
  dataset: string; sources: Source[]; pending_quarantine: number; ledger_differences: number; blocks_monthly_review: boolean;
}
export type Quarantine = {
  id: number; table_name: string; row_ref: string; check_name: string; source_id: string | null; detail: unknown;
}[];

export interface Named { id: number; name: string }
export interface Manage {
  accounts: Named[]; assets: Named[]; reserves: Named[];
  sips: (Named & { amount: string; day: number })[];
  waiting: (Named & { amount: string; due: string })[];
  differences: { id: number; account: string; asset: string; as_of: string; ledger_units: string; statement_units: string }[];
}
export interface SavingsPreview {
  proposed: string; certainty: "KNOWN" | "ASSUMED"; balance: M; fixed: string[]; already_saved: boolean; saved_later: string | null;
  months: { month: string; money_in: M; fixed_out: M; other_out: M; balance: M }[];
}

export interface FromSpending {
  field: string; now: M | null; found: M; months: number; same: boolean;
  unplaced: M | null; fund_now: M | null; fund_then: M | null;
}
export interface PolicyState {
  from_spending: FromSpending[];
  dataset: string;
  asset_classes: string[];
  funds: { key: string; name: string }[];
  context: Record<string, { value: unknown; certainty: string }>;
  latest: { version: number; status: string; body: Record<string, unknown> } | null;
}
