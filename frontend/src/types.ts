export type Lang = "en" | "ar";

export interface User {
  id: number;
  email: string;
  full_name: string;
  role: "admin" | "reviewer" | string;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface Discrepancy {
  id?: number | null;
  code: string;
  severity: "REJECT" | "REVIEW" | string;
  field_name?: string | null;
  expected_value?: string | null;
  actual_value?: string | null;
  message: string;
}

export interface ExtractedLine {
  description?: string | null;
  item_code?: string | null;
  quantity?: string | number | null;
  unit?: string | null;
  unit_price?: string | number | null;
  line_total?: string | number | null;
  vat_category?: string | null;
}

export interface ExtractedInvoiceJson {
  supplier_name?: string | null;
  supplier_tax_id?: string | null;
  invoice_number?: string | null;
  invoice_date?: string | null;
  due_date?: string | null;
  currency?: string | null;
  po_number?: string | null;
  iban?: string | null;
  net?: string | number | null;
  vat_rate?: string | number | null;
  vat_amount?: string | number | null;
  total?: string | number | null;
  lines?: ExtractedLine[];
}

export interface Extraction {
  id: number;
  reader: "READER_A" | "READER_B" | string;
  engine_name: string;
  raw_text?: string | null;
  parsed_json?: ExtractedInvoiceJson | null;
  duration_ms: number;
  created_at: string;
}

export interface Decision {
  id: number;
  decided_by_user_id?: number | null;
  decision: string;
  reason_code?: string | null;
  reason_text?: string | null;
  created_at: string;
}

export interface JournalLine {
  id: number;
  account_code: string;
  account_name: string;
  debit: string;
  credit: string;
  memo?: string | null;
}

export interface JournalEntry {
  id: number;
  entry_number: string;
  entry_type: "GOODS_RECEIPT" | "INVOICE_POSTING" | "REVERSAL" | string;
  document_id?: number | null;
  grn_id?: number | null;
  reverses_entry_id?: number | null;
  currency: string;
  posting_date: string;
  description: string;
  lines: JournalLine[];
  created_at: string;
}

export interface IngestResponse {
  document_id: number | null;
  correlation_id: string;
  state: string;
  verdict: string;
  duplicate_of_document_id?: number | null;
  journal_entry_number?: string | null;
  discrepancies: Discrepancy[];
}

export interface FieldChange {
  field: string;
  old: unknown;
  new: unknown;
}

export interface OriginalBankMismatch {
  field_name: string;
  expected_value?: string | null;
  actual_value?: string | null;
  message: string;
}

export interface ExtractionCorrection {
  id: number;
  document_id: number;
  corrected_by_user_id: number;
  corrected_by_email?: string | null;
  original_json?: ExtractedInvoiceJson | null;
  corrected_json: ExtractedInvoiceJson;
  changes: FieldChange[];
  sensitive_fields_changed: string[];
  had_original_bank_mismatch: boolean;
  original_bank_mismatch?: OriginalBankMismatch | null;
  created_at: string;
}

export interface CorrectExtractionResponse {
  document_id: number;
  correction_id: number;
  state: string;
  rerun_verdict: string;
  changes: FieldChange[];
  sensitive_fields_changed: string[];
  had_original_bank_mismatch: boolean;
  original_bank_mismatch?: OriginalBankMismatch | null;
  effective_extraction: ExtractedInvoiceJson;
  discrepancies: Discrepancy[];
}

export interface DocumentDetail {
  id: number;
  correlation_id: string;
  filename: string;
  sha256: string;
  file_size_bytes: number;
  page_count: number;
  input_type: string;
  language: string;
  state: string;
  vendor_id?: number | null;
  po_id?: number | null;
  normalized_invoice_number?: string | null;
  invoice_date?: string | null;
  currency?: string | null;
  net_amount?: string | null;
  vat_amount?: string | null;
  total_amount?: string | null;
  number_released: boolean;
  n8n_resume_url?: string | null;
  created_at: string;
  updated_at: string;
  extractions: Extraction[];
  discrepancies: Discrepancy[];
  decisions: Decision[];
  journal_entries: JournalEntry[];
  effective_extraction?: ExtractedInvoiceJson | null;
  corrections?: ExtractionCorrection[];
  sensitive_fields_changed?: string[];
  original_bank_mismatch?: OriginalBankMismatch | null;
}

export interface ExceptionSummary {
  id: number;
  correlation_id: string;
  filename: string;
  state: string;
  language: string;
  input_type: string;
  vendor_id?: number | null;
  po_id?: number | null;
  normalized_invoice_number?: string | null;
  invoice_date?: string | null;
  currency?: string | null;
  total_amount?: string | null;
  created_at: string;
  discrepancies: Discrepancy[];
}

export interface DecideExceptionResponse {
  document_id: number;
  state: string;
  decision: string;
  journal_entry_number?: string | null;
  n8n_resumed: boolean;
}

export interface LedgerResponse {
  entry_count: number;
  all_balanced: boolean;
  entries: JournalEntry[];
}

export interface POLine {
  id: number;
  line_number: number;
  item_code: string;
  description_en: string;
  description_ar: string;
  unit: string;
  ordered_qty: string;
  billed_qty: string;
  received_qty: string;
  unit_price: string;
  vat_category: string;
  line_total: string;
}

export interface GRNSummary {
  id: number;
  grn_number: string;
  received_date: string;
  notes?: string | null;
}

export interface PurchaseOrder {
  id: number;
  po_number: string;
  vendor_id: number;
  vendor_code: string;
  vendor_name_en: string;
  vendor_name_ar: string;
  country_code: string;
  currency: string;
  status: string;
  issue_date: string;
  expiry_date: string;
  total_amount: string;
  lines: POLine[];
  goods_receipts: GRNSummary[];
}

export interface Vendor {
  id: number;
  code: string;
  name_en: string;
  name_ar: string;
  tax_id: string;
  country_code: string;
  currency: string;
  iban: string;
  status: "APPROVED" | "PENDING" | "BLOCKED" | string;
}

export interface AuditEvent {
  id: number;
  correlation_id: string;
  entity_type: string;
  entity_id: string;
  action: string;
  actor_user_id?: number | null;
  actor_role: string;
  payload?: Record<string, unknown> | null;
  created_at: string;
}
