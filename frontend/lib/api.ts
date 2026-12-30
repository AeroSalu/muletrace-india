export type Txn = { txn_id: string; src: string; dst: string; amount: number; ts: string; channel: string };
export type GNode = { id: string; score: number | null; band: Band | null; member: boolean; cash: boolean; hop?: number | null };
export type Band = 'Low' | 'Review' | 'Elevated' | 'High';
export type Link = { label: string; text: string; accounts: string[] };
export type RingRow = {
  ring_id: string; size: number; priority: number; inflow: number; cash_out: number; business_out: number; transfers: number;
  start_txn: string | null; reported: boolean; links: Link[]; start: string; end: string;
};
export type Ring = RingRow & { members: string[]; nodes: GNode[]; transactions: Txn[] };
export type Report = { txn_id: string; amount: number; victim: string; first_account: string; paid_at: string; reported_at: string; ring_id: string | null };
export type Quality = {
  rows_read: number; rows_used: number; rows_dropped: number; checks: Record<string, number>; accounts: number; accounts_without_device: number;
  has_devices: boolean; has_labels: boolean; start: string; end: string; total_amount: number;
};
export type Summary = {
  id: string; name: string; quality: Quality; bands: Record<Band, number>; alerts: number; settings: Record<string, number>;
  defaults: Record<string, number>; limits: Record<string, [number, number]>; rings: RingRow[]; reports: Report[];
};
export type AlertRow = { account_id: string; score: number; band: Band; alert: boolean; ring_id: string | null; reasons: string[]; checks: string[]; top_reason: string; why_clear?: string };
export type Signal = { key: string; label: string; text: string; points: number; txns: string[]; accounts: string[] };
export type Check = { label: string; text: string; points: number };
export type Account = {
  account_id: string; score: number; band: Band; alert: boolean; limit: string | null; ring_id: string | null; bank: string | null; opened_on: string | null;
  devices: string[]; received: number; sent: number; payments: number; signals: Signal[]; context: Check[]; transactions: (Txn & { evidence: boolean })[];
};
export type Step = Txn & { seconds: number; hop: number; traced: [number, number, number]; holding: Record<string, [number, number, number]>; cash: number };
export type Holder = {
  account_id: string; low: number; mid: number; high: number; hop: number; score: number; arrived: string | null; action: 'review_hold' | 'notify';
  rank?: number; ring_id: string | null;
};
export type Trace = {
  txn_id: string; victim: string; amount: number; start: string; hours: number; steps: Step[]; accounts: Holder[]; cash: number; recoverable: number;
  top3: number; layer1: number; hops: number; nodes: GNode[];
};
export type Timeline = { txn_id: string; amount: number; points: { hours: number; first: number; top3: number; recoverable: number; cash: number }[] };
export type CaseRow = { id: string; title: string; status: string; notes: string; created_at: string; updated_at: string; accounts: number; recoverable: number | null };
export type Case = Omit<CaseRow, 'accounts' | 'recoverable'> & {
  snapshot: { dataset: string; summary: string; accounts: { account_id: string; score: number; band: Band; signals: Signal[]; context: Check[] }[]; transactions: Txn[]; trace: Trace | null };
  history: Entry[];
};
export type Suggestion = { setting: string; signal: string; current: number; proposed: number; ordinary: number; suspicious: number };
export type FeedbackState = { verdicts: Record<string, string>; suggestions: Suggestion[] };
export type Measured = { flagged: number; correct: number; false_alerts: number; missed: number; precision: number; recall: number; mules: number; honest: number; false_alert_rate: number };
export type Metric = { flagged: number; correct: number; false_alerts: number; false_alert_rate: number; missed: number; precision: number; recall: number; f1: number };
export type Evaluation = {
  test_seeds: number[]; payments: number; accounts: number; mules: number; muletrace: Metric; simple_rule: Metric; victims_flagged: number;
  rings: { total: number; found: number; by_kind: Record<string, { found: number; total: number }>; member_precision: number };
  lookalikes: { total: number; flagged: number; flagged_by_simple_rule: number };
  tracing: { reported_amount: number; still_in_reviewable_accounts: number; in_top_three: number; in_first_account: number; top_three_share: number; first_account_share: number };
  stress_tests: Record<string, { what: string; muletrace: Metric; simple_rule: Metric; rings_found: number; rings_total: number }>;
};

export type Role = 'viewer' | 'analyst' | 'supervisor';
export type Action = 'case.write' | 'case.export' | 'feedback' | 'data.upload' | 'case.decide' | 'rules.change' | 'team.manage' | 'activity.read';
export type Me = { id: string; team_id: string; team: string; demo: boolean; username: string | null; name: string; role: Role; must_change: boolean; can: Action[] };
export type Person = { id: string; username: string | null; name: string; role: Role; active: boolean; must_change: boolean };
export type Entry = { id: string; who: string; role: Role; action: string; target: string | null; at: string };

/** Sent on the window when the server says the session is over. */
export const SIGNED_OUT = 'muletrace-signed-out';
export class ApiError extends Error { constructor(text: string, readonly status: number) { super(text); } }

async function send(path: string, init: RequestInit = {}): Promise<Response> {
  const headers: Record<string, string> = { 'X-Requested-With': 'MuleTrace' }; // the server refuses changes without it, which stops other websites acting for you
  if (typeof init.body === 'string') headers['Content-Type'] = 'application/json';
  let res: Response;
  try {
    res = await fetch(`/api${path}`, { ...init, headers });
  } catch {
    throw new Error('The server did not answer. If this is the free hosted demo, wait a minute and try again.');
  }
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    if (res.status === 401 && !path.startsWith('/auth/')) dispatchEvent(new Event(SIGNED_OUT));
    throw new ApiError(typeof body?.detail === 'string' ? body.detail : `The request failed (${res.status}).`, res.status);
  }
  return res;
}

export const get = async <T,>(path: string): Promise<T> => (await send(path)).json();
export const post = async <T,>(path: string, body: unknown, method = 'POST'): Promise<T> => (await send(path, { method, body: JSON.stringify(body) })).json();
export async function upload(files: File[]): Promise<Summary> {
  const form = new FormData();
  files.forEach((f) => form.append('files', f));
  return (await send('/analyses', { method: 'POST', body: form })).json();
}
export async function download(caseId: string, kind: 'pdf' | 'csv' | 'graph') {
  const blob = await (await send(`/cases/${caseId}/export/${kind}`)).blob();
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `${caseId}.${kind === 'graph' ? 'graphml' : kind}`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 10_000);
}
