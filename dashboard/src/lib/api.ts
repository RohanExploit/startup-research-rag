/**
 * API client for Company Brain FastAPI backend (127.0.0.1:8000)
 * All types mirror the actual Pydantic response models in api/main.py
 */

export const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE?.replace(/\/+$/, "") || "http://127.0.0.1:8000";

/**
 * Optional admin API key. When the backend runs with REQUIRE_API_KEY=1, set
 * NEXT_PUBLIC_API_KEY at build time and every request carries X-API-Key.
 * Left undefined for local dev, where the backend gate is off.
 */
const API_KEY = process.env.NEXT_PUBLIC_API_KEY;

/**
 * fetch wrapper: prepends API_BASE (pass a leading-slash path) and injects the
 * X-API-Key header when configured. Use this instead of raw fetch everywhere so
 * the auth gate and base URL live in exactly one place.
 */
export function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  if (API_KEY) headers.set("X-API-Key", API_KEY);
  return fetch(`${API_BASE}${path}`, { ...init, headers });
}

/**
 * Build an absolute API URL for EventSource/SSE, which cannot set request
 * headers — so the key rides as an ?api_key= query param the backend also
 * accepts. No key configured → plain URL.
 */
export function apiUrl(path: string): string {
  const url = `${API_BASE}${path}`;
  if (!API_KEY) return url;
  return url + (path.includes("?") ? "&" : "?") + `api_key=${encodeURIComponent(API_KEY)}`;
}

export type QueryType = "FACT" | "LOCAL" | "GLOBAL" | "TABULAR";

/** One document the answer was built from. Emitted by the retrieval path only. */
export interface SourceRef {
  source: string;
  section?: string | null;
}

export interface QueryResponse {
  query_type: QueryType;
  answer: string;
  context_used: string;
  debug_sql?: string | null;
  original_qtype?: string | null;
  provider?: string | null;
  metadata: {
    fallback_reason?: string;
    sources?: SourceRef[];
    [key: string]: unknown;
  };
}

export interface OllamaStatus {
  reachable: boolean;
  model: string;
  base_url?: string;
  vram_used_gb: number | null;
  vram_total_gb: number | null;
}

export interface TenantInfo {
  tenant_id: string;
  registered: boolean;
  description: string;
  doc_count: number;
  last_indexed_at: string | null;
  has_pipeline_output: boolean;
  has_bm25?: boolean;
}

export interface AdminStatus {
  ollama: OllamaStatus;
  provider?: string;
  tenants: TenantInfo[];
  registered_tenant_count: number;
  total_docs: number;
  timestamp: string;
}

export async function postQuery(
  query: string,
  tenant_id: string,
  signal?: AbortSignal
): Promise<QueryResponse> {
  const res = await apiFetch(`/query`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query, tenant_id }),
    signal,
  });
  if (!res.ok) {
    const detail = await res.text().catch(() => res.statusText);
    throw new Error(`API error ${res.status}: ${detail}`);
  }
  return res.json();
}

export interface StreamCallbacks {
  onMetadata?: (meta: Record<string, unknown>) => void;
  onToken?: (token: string) => void;
  onDone?: (info: Record<string, unknown>) => void;
  onError?: (err: string) => void;
}

export async function streamQuery(
  query: string,
  tenant_id: string,
  callbacks: StreamCallbacks,
  signal?: AbortSignal
): Promise<void> {
  const res = await apiFetch(`/query/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query, tenant_id }),
    signal,
  });
  if (!res.ok || !res.body) {
    const detail = await res.text().catch(() => res.statusText);
    throw new Error(`Stream error ${res.status}: ${detail}`);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let currentEvent = "message";
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";
    for (const rawLine of lines) {
      const line = rawLine.trim();
      if (line.startsWith("event:")) {
        currentEvent = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        const dataStr = line.slice(5).trim();
        try {
          const parsed = JSON.parse(dataStr);
          if (currentEvent === "metadata") callbacks.onMetadata?.(parsed);
          else if (currentEvent === "token") callbacks.onToken?.(String(parsed.token ?? ""));
          else if (currentEvent === "done") callbacks.onDone?.(parsed);
          else if (currentEvent === "error") callbacks.onError?.(String(parsed.error ?? dataStr));
        } catch {
          if (currentEvent === "token") callbacks.onToken?.(dataStr);
        }
      }
    }
  }
}

export async function getTenants(): Promise<{ id: string; doc_count: number; student_count: number; has_manifest: boolean; has_duckdb: boolean; has_bm25?: boolean; last_indexed: string | null }[]> {
  const res = await apiFetch(`/tenants`);
  if (!res.ok) throw new Error(`Failed to fetch tenants: ${res.status}`);
  const data = await res.json();
  return data.tenants ?? [];
}

export async function createTenant(tenant_id: string, description = ""): Promise<{ tenant_id: string; created: boolean }> {
  const res = await apiFetch(`/tenants`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ tenant_id, description }),
  });
  if (!res.ok) {
    const detail = await res.text().catch(() => res.statusText);
    throw new Error(`Create tenant failed (${res.status}): ${detail}`);
  }
  return res.json();
}

export async function deleteDocument(tenant_id: string, filename: string): Promise<{ deleted: boolean; reindexed: boolean }> {
  const res = await apiFetch(`/documents/${encodeURIComponent(tenant_id)}/${encodeURIComponent(filename)}`, {
    method: "DELETE",
  });
  if (!res.ok) {
    const detail = await res.text().catch(() => res.statusText);
    throw new Error(`Delete document failed (${res.status}): ${detail}`);
  }
  return res.json();
}

export async function reindexTenant(tenant_id: string): Promise<{ status: string }> {
  const res = await apiFetch(`/documents/${encodeURIComponent(tenant_id)}/reindex`, {
    method: "POST",
  });
  if (!res.ok) {
    const detail = await res.text().catch(() => res.statusText);
    throw new Error(`Reindex failed (${res.status}): ${detail}`);
  }
  return res.json();
}

export async function resolveReview(
  tenant_id: string,
  record_id: string | number,
  action: "approve" | "reject",
  notes = ""
): Promise<{ resolved: boolean }> {
  const res = await apiFetch(
    `/review/${encodeURIComponent(tenant_id)}/${encodeURIComponent(String(record_id))}/resolve`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, notes }),
    }
  );
  if (!res.ok) {
    const detail = await res.text().catch(() => res.statusText);
    throw new Error(`Resolve review failed (${res.status}): ${detail}`);
  }
  return res.json();
}

export async function getAdminStatus(): Promise<AdminStatus> {
  const res = await apiFetch(`/admin/status`, {
    next: { revalidate: 0 },
  } as RequestInit);
  if (!res.ok) throw new Error(`Status fetch failed: ${res.status}`);
  return res.json();
}

export async function getHealth(): Promise<boolean> {
  try {
    const res = await apiFetch(`/health`, { signal: AbortSignal.timeout(2000) });
    return res.ok;
  } catch {
    return false;
  }
}

/** Parse the answer field to detect its type and extract structured data */
export type AnswerKind =
  | { kind: "disambiguation"; options: { index: number; name: string; roll: string; score: number }[]; extracted: string }
  | { kind: "student_record"; raw: string }
  | { kind: "text"; raw: string }
  | { kind: "error"; raw: string };

export function classifyAnswer(answer: string): AnswerKind {
  // Disambiguation: "Did you mean one of these? (Extracted: 'name')"
  if (answer.startsWith("Did you mean one of these?")) {
    const extractedMatch = answer.match(/Extracted: '([^']+)'/);
    const extracted = extractedMatch ? extractedMatch[1] : "";
    const lines = answer.split("\n").slice(1);
    const options: { index: number; name: string; roll: string; score: number }[] = [];
    for (const line of lines) {
      // "1. Name Here (Roll: 22051470) - Match Score: 95.0"
      const m = line.match(/^(\d+)\.\s+(.+?)\s+\(Roll:\s+(\S+)\)\s+-\s+Match Score:\s+([\d.]+)/);
      if (m) options.push({ index: parseInt(m[1]), name: m[2], roll: m[3], score: parseFloat(m[4]) });
    }
    return { kind: "disambiguation", options, extracted };
  }

  // Student record: starts with the emoji header from tabular_queries.py L103
  if (answer.startsWith("🎓 **Student Record for")) {
    return { kind: "student_record", raw: answer };
  }

  // Error cases from tabular_queries.py L191, L200
  if (
    answer.startsWith("Could not extract") ||
    answer.startsWith("Student matching") ||
    answer.startsWith("I don't have enough")
  ) {
    return { kind: "error", raw: answer };
  }

  return { kind: "text", raw: answer };
}

/** Parse student record markdown into structured data */
export interface StudentRecord {
  name: string;
  rollNo: string;
  result: "PASS" | "FAIL" | string;
  sgpa: string;
  isSupply: boolean;
  seatCancelled: boolean;
  totalMarks: string | null;
  subjects: { code: string; grade: string; point: string }[];
}

export function parseStudentRecord(raw: string): StudentRecord {
  const lines = raw.split("\n").map(l => l.trim()).filter(Boolean);
  const name = (lines[0].match(/\*\*Student Record for (.+)\*\*/) || [])[1] || "";
  const rollNo = (lines[1]?.match(/`([^`]+)`/) || [])[1] || "";
  const resultLine = lines[2] || "";
  const result = resultLine.includes("PASS") ? "PASS" : resultLine.includes("FAIL") ? "FAIL" : "UNKNOWN";
  const sgpa = (lines[3]?.match(/\*\*([\d.]+|N\/A)\*\*/) || [])[1] || "N/A";
  const isSupply = lines.some(l => l.includes("Supplementary Exam"));
  const seatCancelled = lines.some(l => l.includes("Seat Cancelled"));
  const totalMarksLine = lines.find(l => l.includes("Total Marks:"));
  const totalMarks = totalMarksLine ? (totalMarksLine.match(/:\s*(\d+)/) || [])[1] || null : null;

  const subjects: { code: string; grade: string; point: string }[] = [];
  for (const l of lines) {
    const m = l.match(/•\s+`([^`]+)`.*Grade \*\*([^*]+)\*\*.*Point:\s*([\d.]+)/);
    if (m) subjects.push({ code: m[1], grade: m[2], point: m[3] });
  }

  return { name, rollNo, result, sgpa, isSupply, seatCancelled, totalMarks, subjects };
}
