import type {
  AuditEvent,
  CorrectExtractionResponse,
  DecideExceptionResponse,
  DocumentDetail,
  ExceptionSummary,
  ExtractedInvoiceJson,
  IngestResponse,
  JournalEntry,
  LedgerResponse,
  LoginResponse,
  PurchaseOrder,
  User,
  Vendor,
} from "./types";

const API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") ||
  "http://localhost:8000/api/v1";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  token?: string | null
): Promise<T> {
  const headers = new Headers(options.headers);
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(options.body instanceof FormData) && options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const resp = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const data = (await resp.json()) as { detail?: string };
      if (data.detail) detail = data.detail;
    } catch {
      // keep fallback detail
    }
    throw new ApiError(resp.status, detail);
  }
  return (await resp.json()) as T;
}

export const api = {
  login: (email: string, password: string) =>
    request<LoginResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),

  me: (token: string) => request<User>("/auth/me", {}, token),

  ingestPdf: (token: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<IngestResponse>("/documents/ingest", { method: "POST", body: form }, token);
  },

  listExceptions: (token: string, state = "EXCEPTION_REVIEW") =>
    request<ExceptionSummary[]>(
      `/exceptions?state=${encodeURIComponent(state)}`,
      {},
      token
    ),

  getDocument: (token: string, docId: number) =>
    request<DocumentDetail>(`/documents/${docId}`, {}, token),

  fetchDocumentPdfUrl: async (token: string, docId: number): Promise<string> => {
    const resp = await fetch(`${API_BASE}/documents/${docId}/file`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!resp.ok) {
      throw new ApiError(resp.status, "Could not load PDF file");
    }
    const blob = await resp.blob();
    return URL.createObjectURL(blob);
  },

  decideException: (
    token: string,
    docId: number,
    payload: { decision: "APPROVED" | "REJECTED"; reason_code?: string; reason_text?: string }
  ) =>
    request<DecideExceptionResponse>(
      `/exceptions/${docId}/decide`,
      { method: "POST", body: JSON.stringify(payload) },
      token
    ),

  correctExtraction: (token: string, docId: number, payload: ExtractedInvoiceJson) =>
    request<CorrectExtractionResponse>(
      `/exceptions/${docId}/correct`,
      { method: "POST", body: JSON.stringify(payload) },
      token
    ),

  exportCorrections: async (token: string, format: "jsonl" | "json" = "jsonl"): Promise<Blob> => {
    const resp = await fetch(`${API_BASE}/corrections/export?format=${format}`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!resp.ok) {
      let detail = `HTTP ${resp.status}`;
      try {
        const data = (await resp.json()) as { detail?: string };
        if (data.detail) detail = data.detail;
      } catch {
        // fallback
      }
      throw new ApiError(resp.status, detail);
    }
    return resp.blob();
  },

  releaseInvoiceNumber: (token: string, docId: number, reason: string) =>
    request<{ document_id: number; number_released: boolean }>(
      `/documents/${docId}/release-number`,
      { method: "POST", body: JSON.stringify({ reason }) },
      token
    ),

  getLedger: (token: string, entryType?: string) => {
    const qs = entryType ? `?entry_type=${encodeURIComponent(entryType)}` : "";
    return request<LedgerResponse>(`/ledger${qs}`, {}, token);
  },

  reverseLedgerEntry: (token: string, entryId: number, reason: string) =>
    request<JournalEntry>(
      `/ledger/${entryId}/reverse`,
      { method: "POST", body: JSON.stringify({ reason }) },
      token
    ),

  getPurchaseOrders: (token: string) => request<PurchaseOrder[]>("/purchase-orders", {}, token),

  getVendors: (token: string) => request<Vendor[]>("/vendors", {}, token),

  updateVendor: (
    token: string,
    vendorId: number,
    payload: { status?: string; iban?: string }
  ) =>
    request<Vendor>(
      `/vendors/${vendorId}`,
      { method: "PATCH", body: JSON.stringify(payload) },
      token
    ),

  getAuditEvents: (token: string, params?: { correlation_id?: string; entity_id?: string }) => {
    const sp = new URLSearchParams();
    sp.set("limit", "150");
    if (params?.correlation_id) sp.set("correlation_id", params.correlation_id);
    if (params?.entity_id) sp.set("entity_id", params.entity_id);
    return request<AuditEvent[]>(`/audit?${sp.toString()}`, {}, token);
  },
};
