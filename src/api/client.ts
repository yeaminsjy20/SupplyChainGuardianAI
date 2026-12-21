import type { UserRole } from '../i18n';
import {
  apiErrorSchema,
  approvalDecideResponseSchema,
  auditVerifyResponseSchema,
  benchmarkResponseSchema,
  bomLedgerResponseSchema,
  bomResponseSchema,
  challanCommitResponseSchema,
  challanExtractResponseSchema,
  challanReviewResponseSchema,
  challanUploadResponseSchema,
  approvalDraftSchema,
  approvalListSchema,
  copilotResponseSchema,
  createPoResponseSchema,
  demoResetSchema,
  draftGenerationSchema,
  importCsvResponseSchema,
  patchBomItemResponseSchema,
  reallocateResponseSchema,
  stockAdjustResponseSchema,
  stockAdjustmentDecideResponseSchema,
  stockAdjustmentsResponseSchema,
  switchDecisionSchema,
  dashboardSchema,
  demoSwitchResponseSchema,
  healthSchema,
  poListSchema,
  readinessSchema,
  suppliersResponseSchema,
  switchSimulateResponseSchema,
  type ApiErrorBody,
  type ApprovalDecideResponse,
  type AuditVerifyResponse,
  type BenchmarkResponse,
  type BomLedgerResponse,
  type BomResponse,
  type ChallanCommitRequest,
  type ChallanCommitResponse,
  type ChallanExtractRequest,
  type ChallanExtractResponse,
  type ChallanReviewResponse,
  type ChallanUploadResponse,
  type ApprovalDraftApi,
  type CopilotResponse,
  type CreatePoResponse,
  type DemoResetResponse,
  type ImportCsvResponse,
  type PatchBomItemResponse,
  type StockAdjustResponse,
  type StockAdjustmentDecideResponse,
  type StockAdjustmentsResponse,
  type StockReasonCode,
  type SwitchDecision,
  type DashboardResponse,
  type DemoSwitchResponse,
  type HealthResponse,
  type PoList,
  type ReadinessResponse,
  type SuppliersResponse,
  type SwitchSimulateRequest,
  type SwitchSimulateResponse,
} from './types';
import type { z } from 'zod';

const API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '') ||
  'http://localhost:8000/api/v1';

const READ_TIMEOUT_MS = 25000;
const AI_TIMEOUT_MS = 20000;

let authToken: string | null = null;

export type ApiSuccess<T> = {
  ok: true;
  offline: false;
  status: number;
  body: T;
};

export type ApiFailure =
  | { ok: false; offline: true; status: 0; body: null }
  | { ok: false; offline: false; status: number; body: ApiErrorBody | null; parseError?: string };

export type ApiResult<T> = ApiSuccess<T> | ApiFailure;

export function setAuthToken(token: string | null) {
  authToken = token;
}

export function getAuthToken(): string | null {
  return authToken;
}

export function getApiBase(): string {
  return API_BASE;
}

function offlineResult(): ApiFailure {
  return { ok: false, offline: true, status: 0, body: null };
}

async function fetchWithTimeout(
  url: string,
  options: RequestInit = {},
  timeoutMs = READ_TIMEOUT_MS,
): Promise<Response> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const headers = new Headers(options.headers);
    if (authToken && !headers.has('Authorization')) {
      headers.set('Authorization', `Bearer ${authToken}`);
    }
    return await fetch(url, { ...options, headers, signal: controller.signal });
  } finally {
    window.clearTimeout(timer);
  }
}

async function readJson(res: Response): Promise<unknown> {
  const text = await res.text();
  if (!text) return null;
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return null;
  }
}

async function requestJson<T>(
  path: string,
  schema: z.ZodType<T>,
  options: RequestInit = {},
  timeoutMs = READ_TIMEOUT_MS,
): Promise<ApiResult<T>> {
  try {
    const res = await fetchWithTimeout(`${API_BASE}${path}`, options, timeoutMs);
    const payload = await readJson(res);
    if (!res.ok) {
      if (res.status === 401) setAuthToken(null);
      const parsedError = apiErrorSchema.safeParse(payload);
      return {
        ok: false,
        offline: false,
        status: res.status,
        body: parsedError.success ? parsedError.data : null,
      };
    }
    const parsed = schema.safeParse(payload);
    if (!parsed.success) {
      return {
        ok: false,
        offline: false,
        status: res.status,
        body: null,
        parseError: parsed.error.message,
      };
    }
    return { ok: true, offline: false, status: res.status, body: parsed.data };
  } catch {
    return offlineResult();
  }
}

function jsonBody(body: unknown, method: 'POST' | 'PATCH' = 'POST'): RequestInit {
  return {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  };
}

export async function getHealth(): Promise<ApiResult<HealthResponse>> {
  return requestJson('/health', healthSchema, {}, 2500);
}

export async function getReadiness(): Promise<ApiResult<ReadinessResponse>> {
  return requestJson('/health/ready', readinessSchema);
}

export async function checkBackendHealth(): Promise<boolean> {
  const result = await getHealth();
  return result.ok;
}

export async function demoSwitch(role: UserRole): Promise<ApiResult<DemoSwitchResponse>> {
  const result = await requestJson(
    '/auth/demo-switch',
    demoSwitchResponseSchema,
    jsonBody({ role }),
  );
  if (result.ok) setAuthToken(result.body.access_token);
  return result;
}

export async function demoSwitchRole(role: UserRole): Promise<string | null> {
  const result = await demoSwitch(role);
  return result.ok ? result.body.access_token : null;
}

export async function getDashboard(): Promise<ApiResult<DashboardResponse>> {
  return requestJson('/dashboard', dashboardSchema);
}

export async function getPos(): Promise<ApiResult<PoList>> {
  return requestJson('/pos', poListSchema);
}

export async function getBom(poNumber: string): Promise<ApiResult<BomResponse>> {
  return requestJson(`/bom/${encodeURIComponent(poNumber)}`, bomResponseSchema);
}

export async function extractChallan(
  body: ChallanExtractRequest,
): Promise<ApiResult<ChallanExtractResponse>> {
  return requestJson('/ocr/challans/extract', challanExtractResponseSchema, jsonBody(body), AI_TIMEOUT_MS);
}

export async function commitChallan(
  challanId: string,
  body: ChallanCommitRequest = {},
): Promise<ApiResult<ChallanCommitResponse>> {
  return requestJson(
    `/ocr/challans/${encodeURIComponent(challanId)}/commit`,
    challanCommitResponseSchema,
    jsonBody(body),
  );
}

export async function uploadChallan(
  file: File,
  poRef: string,
): Promise<ApiResult<ChallanUploadResponse>> {
  const form = new FormData();
  form.append('file', file);
  form.append('po_ref', poRef);
  return requestJson('/ocr/challans', challanUploadResponseSchema, { method: 'POST', body: form }, AI_TIMEOUT_MS);
}

export async function reviewChallan(
  challanId: string,
  body: { qty: number; unit_price_usd: number; total_usd: number },
): Promise<ApiResult<ChallanReviewResponse>> {
  return requestJson(
    `/ocr/challans/${encodeURIComponent(challanId)}`,
    challanReviewResponseSchema,
    jsonBody(body, 'PATCH'),
  );
}

export async function resetDemo(): Promise<ApiResult<DemoResetResponse>> {
  return requestJson('/demo/reset', demoResetSchema, { method: 'POST' });
}

export async function saveSwitchDecision(
  body: SwitchSimulateRequest & { po_number?: string },
): Promise<ApiResult<SwitchDecision>> {
  return requestJson('/switch/decisions', switchDecisionSchema, jsonBody(body));
}

export async function reallocateMoq(body: {
  decision_id: string;
  target_po_number: string;
  kg: number;
}): Promise<ApiResult<z.infer<typeof reallocateResponseSchema>>> {
  return requestJson('/switch/reallocate', reallocateResponseSchema, jsonBody(body));
}

export async function generateDecisionDrafts(
  decisionId: string,
): Promise<ApiResult<z.infer<typeof draftGenerationSchema>>> {
  return requestJson(
    `/switch/decisions/${encodeURIComponent(decisionId)}/drafts`,
    draftGenerationSchema,
    { method: 'POST' },
  );
}

export async function listApprovals(): Promise<ApiResult<z.infer<typeof approvalListSchema>>> {
  return requestJson('/approvals', approvalListSchema);
}

export async function patchApproval(
  draftId: string,
  body: { subject?: string; body?: string; version: number },
): Promise<ApiResult<ApprovalDraftApi>> {
  return requestJson(
    `/approvals/${encodeURIComponent(draftId)}`,
    approvalDraftSchema,
    jsonBody(body, 'PATCH'),
  );
}

export async function simulateSwitch(
  body: SwitchSimulateRequest,
): Promise<ApiResult<SwitchSimulateResponse>> {
  return requestJson('/switch/simulate', switchSimulateResponseSchema, jsonBody(body));
}

export async function getSuppliers(): Promise<ApiResult<SuppliersResponse>> {
  return requestJson('/suppliers', suppliersResponseSchema);
}

export async function getSupplierBenchmark(
  globalSupplierKey: string,
): Promise<ApiResult<BenchmarkResponse>> {
  return requestJson(
    `/suppliers/${encodeURIComponent(globalSupplierKey)}/benchmarks`,
    benchmarkResponseSchema,
  );
}

export async function queryCopilot(query: string): Promise<ApiResult<CopilotResponse>> {
  return requestJson('/copilot/query', copilotResponseSchema, jsonBody({ query }), AI_TIMEOUT_MS);
}

export async function decideApproval(
  draftId: string,
  status: string,
  version: number = 1,
): Promise<ApiResult<ApprovalDecideResponse>> {
  return requestJson(
    `/approvals/${encodeURIComponent(draftId)}/decide`,
    approvalDecideResponseSchema,
    jsonBody({ status, version }),
  );
}

export async function createPo(body: {
  po_number: string;
  buyer_code: string;
  supplier_name: string;
  style: string;
  qty: number;
  etd?: string;
  days_to_cutoff?: number;
  vessel_name?: string;
  air_freight_risk_usd?: number;
  unit_price_usd?: number;
  cm_cost_usd?: number;
  grams_per_unit?: number;
  wastage_pct?: number;
  on_hand_kg?: number;
  notes?: string;
}): Promise<ApiResult<CreatePoResponse>> {
  return requestJson('/pos', createPoResponseSchema, jsonBody(body));
}

export async function importPosCsv(file: File): Promise<ApiResult<ImportCsvResponse>> {
  const form = new FormData();
  form.append('file', file);
  return requestJson('/pos/import-csv', importCsvResponseSchema, { method: 'POST', body: form }, AI_TIMEOUT_MS);
}

export async function patchBomItem(
  poNumber: string,
  itemId: string,
  wastagePct: number,
): Promise<ApiResult<PatchBomItemResponse>> {
  return requestJson(
    `/bom/${encodeURIComponent(poNumber)}/items/${encodeURIComponent(itemId)}`,
    patchBomItemResponseSchema,
    jsonBody({ wastage_pct: wastagePct }, 'PATCH'),
  );
}

export async function adjustStockItem(
  poNumber: string,
  itemId: string,
  body: {
    mode: 'delta' | 'set';
    qty: number;
    reason_code: StockReasonCode;
    note: string;
    expected_inventory_rev: number;
  },
  idempotencyKey: string,
): Promise<ApiResult<StockAdjustResponse>> {
  return requestJson(
    `/bom/${encodeURIComponent(poNumber)}/items/${encodeURIComponent(itemId)}/adjust`,
    stockAdjustResponseSchema,
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Idempotency-Key': idempotencyKey,
      },
      body: JSON.stringify(body),
    },
  );
}

export async function getBomLedger(
  poNumber: string,
  itemId?: string,
): Promise<ApiResult<BomLedgerResponse>> {
  const qs = itemId ? `?item_id=${encodeURIComponent(itemId)}` : '';
  return requestJson(`/bom/${encodeURIComponent(poNumber)}/ledger${qs}`, bomLedgerResponseSchema);
}

export async function listStockAdjustments(
  statusFilter = 'pending_approval',
): Promise<ApiResult<StockAdjustmentsResponse>> {
  return requestJson(
    `/stock-adjustments?status_filter=${encodeURIComponent(statusFilter)}`,
    stockAdjustmentsResponseSchema,
  );
}

export async function decideStockAdjustment(
  eventId: string,
  decision: 'approve' | 'reject',
  note = '',
): Promise<ApiResult<StockAdjustmentDecideResponse>> {
  return requestJson(
    `/stock-adjustments/${encodeURIComponent(eventId)}/decide`,
    stockAdjustmentDecideResponseSchema,
    jsonBody({ decision, note }),
  );
}

export async function verifyAuditChain(): Promise<ApiResult<AuditVerifyResponse>> {
  return requestJson('/audit/verify', auditVerifyResponseSchema);
}

export async function downloadApprovalPdf(draftId: string): Promise<ApiResult<Blob>> {
  try {
    const res = await fetchWithTimeout(
      `${API_BASE}/approvals/${encodeURIComponent(draftId)}/pdf`,
      {},
      AI_TIMEOUT_MS,
    );
    if (!res.ok) {
      const payload = await readJson(res);
      const parsedError = apiErrorSchema.safeParse(payload);
      return {
        ok: false,
        offline: false,
        status: res.status,
        body: parsedError.success ? parsedError.data : null,
      };
    }
    const blob = await res.blob();
    return { ok: true, offline: false, status: res.status, body: blob };
  } catch {
    return offlineResult();
  }
}

/** @deprecated Prefer the status-preserving helpers above. */
export async function apiPostJson<T>(
  path: string,
  body: unknown,
  timeoutMs = READ_TIMEOUT_MS,
): Promise<T | null> {
  try {
    const res = await fetchWithTimeout(`${API_BASE}${path}`, jsonBody(body), timeoutMs);
    if (!res.ok) return null;
    return (await res.json()) as T;
  } catch {
    return null;
  }
}

/** @deprecated Prefer uploadChallan. */
export async function apiUploadChallan<T>(file: File, poRef: string): Promise<T | null> {
  const result = await uploadChallan(file, poRef);
  return result.ok ? (result.body as T) : null;
}
