/**
 * API shapes for FaiazEnd's backend at 80921db (`b/p1-receipt-api`).
 * Update this file if a later backend commit changes a response field.
 */

import { z } from 'zod';
import type { UserRole } from '../i18n';

export const userRoleSchema = z.enum(['Merchandiser', 'Factory MD', 'Buying House']);

export const verdictSchema = z.enum([
  'PRIVACY_MASKED',
  'MATH_MISMATCH',
  'BLOCKED_CUTOFF',
  'NO_SHORTAGE',
  'NOT_ECONOMICAL',
  'INSUFFICIENT_HISTORY',
  'FEASIBLE_WITH_DEADSTOCK',
  'SUPPORTED_APPROVED',
  'OUT_OF_SCOPE',
]);

export const directiveSchema = z.enum([
  'STOP',
  'HUMAN_FIX_REQUIRED',
  'ESCALATE_REVIEW',
  'PROCEED_WITH_REALLOCATION',
  'PROCEED_AND_CITE',
  'ASK_USER',
]);

export type Verdict = z.infer<typeof verdictSchema>;
export type Directive = z.infer<typeof directiveSchema>;

/** FastAPI error body. `detail` is a string, except the OCR math gate. */
export const apiErrorSchema = z.object({
  detail: z.union([
    z.string(),
    z.object({
      verdict: verdictSchema,
      directive: directiveSchema,
      message: z.string(),
    }),
    z.array(z.unknown()),
  ]),
});

export type ApiErrorBody = z.infer<typeof apiErrorSchema>;

export const healthSchema = z.object({
  status: z.literal('ok'),
  service: z.string(),
  version: z.string(),
});

export const readinessSchema = z.object({
  status: z.literal('ready'),
  database: z.string(),
  database_file: z.string().optional(),
  seeded_pos: z.number(),
  rag_chunks_indexed: z.number(),
  scenario_version: z.string().optional(),
  reference_date: z.string().optional(),
  ml_engine: z.string(),
  model_artifact: z.string().nullable().optional(),
  model_loaded: z.boolean().optional(),
  tesseract_languages: z.array(z.string()).optional(),
  optimizer: z.string(),
});

export const demoResetSchema = z.object({
  status: z.literal('reset'),
  scenario_version: z.string(),
  reference_date: z.string(),
  po_409_deficit_kg: z.number(),
});

export const demoSwitchRequestSchema = z.object({
  role: userRoleSchema,
  factory_id: z.string().nullable().optional(),
});

export const demoSwitchResponseSchema = z.object({
  access_token: z.string(),
  token_type: z.literal('bearer'),
  role: userRoleSchema,
  factory_id: z.string(),
  buyer_scope_id: z.string().nullable(),
});

export const factoryDashboardSchema = z.object({
  active_pos: z.number(),
  at_risk_pos: z.number(),
  air_freight_risk_usd: z.number(),
  yarn_deficit_kg: z.number(),
  privacy_masked: z.literal(false),
});

export const buyingHouseDashboardSchema = z.object({
  active_pos: z.number(),
  at_risk_pos: z.number(),
  air_freight_risk_usd: z.null(),
  yarn_deficit_kg: z.number(),
  privacy_masked: z.literal(true),
  buyer_scope_id: z.string().nullable(),
});

export const dashboardSchema = z.union([factoryDashboardSchema, buyingHouseDashboardSchema]);

const poBaseSchema = z.object({
  id: z.string(),
  po_number: z.string(),
  buyer_code: z.string(),
  style: z.string(),
  qty: z.number(),
  etd: z.string(),
  days_to_cutoff: z.number(),
  vessel_name: z.string(),
  bom_readiness_pct: z.number(),
  status: z.string(),
  risk: z.string(),
  supplier_name: z.string(),
  notes: z.string(),
});

export const factoryPoSchema = poBaseSchema.extend({
  air_freight_risk_usd: z.number(),
  unit_price_usd: z.number(),
  cm_cost_usd: z.number(),
});

export const buyingHousePoSchema = poBaseSchema.extend({
  privacy_masked: z.literal(true),
});

export const poListSchema = z.union([z.array(factoryPoSchema), z.array(buyingHousePoSchema)]);

export const bomItemSchema = z.object({
  id: z.string(),
  material: z.string(),
  unit: z.string(),
  required: z.number(),
  on_hand: z.number(),
  allocated: z.number(),
  free: z.number(),
  deficit: z.number(),
  unit_price_usd: z.number(),
  cm_impact_usd: z.number(),
});

export const bomResponseSchema = z.object({
  po_number: z.string(),
  items: z.array(bomItemSchema),
});

export const challanExtractRequestSchema = z.object({
  challan_no: z.string(),
  po_number: z.string().optional(),
  supplier_name: z.string().optional(),
  material: z.string().optional(),
  raw_qty: z.string(),
  raw_unit_price: z.string(),
  raw_total: z.string(),
  unit: z.string().optional(),
});

export const challanExtractionSchema = z.object({
  challan_no: z.string(),
  po_number: z.string(),
  supplier_name: z.string(),
  material: z.string(),
  unit: z.string(),
  stage1_preprocess: z.object({
    deskew_angle_deg: z.number(),
    clahe_applied: z.boolean(),
    width: z.number().optional(),
    height: z.number().optional(),
  }),
  bangla_normalized: z.object({
    qty: z.string(),
    unit_price: z.string(),
    total: z.string(),
  }),
  extracted_qty: z.number(),
  extracted_unit_price_usd: z.number(),
  extracted_total_usd: z.number(),
  expected_total_usd: z.number(),
  math_gate_passed: z.boolean(),
  needs_review: z.boolean().optional(),
  engine: z.string().optional(),
  fields: z
    .array(
      z.object({
        name: z.string(),
        raw: z.string().optional(),
        normalized: z.number().optional(),
        confidence: z.number().optional(),
        box: z.unknown().nullable().optional(),
      }),
    )
    .optional(),
  verdict: verdictSchema,
  directive: directiveSchema,
});

export const challanExtractResponseSchema = challanExtractionSchema.extend({
  id: z.string(),
  needs_review: z.boolean(),
});

export const challanUploadResponseSchema = challanExtractResponseSchema;

export const challanReviewResponseSchema = z.object({
  id: z.string(),
  challan_no: z.string(),
  po_number: z.string(),
  extracted_qty: z.number(),
  extracted_unit_price_usd: z.number(),
  extracted_total_usd: z.number(),
  expected_total_usd: z.number(),
  math_gate_passed: z.boolean(),
  needs_review: z.boolean(),
  reviewed_by: z.string().nullable(),
});

export const challanCommitRequestSchema = z.object({
  qty: z.number().optional(),
  unit_price_usd: z.number().optional(),
  total_usd: z.number().optional(),
});

export const challanCommitResponseSchema = z.object({
  status: z.literal('committed'),
  challan_id: z.string(),
  challan_no: z.string(),
  po_number: z.string(),
  unit: z.string(),
  required_kg: z.number().nullable(),
  on_hand_kg: z.number().nullable(),
  free_kg: z.number().nullable(),
  new_deficit_kg: z.number().nullable(),
  bom_readiness_pct: z.number(),
  audit_hash: z.string(),
  verdict: z.literal('SUPPORTED_APPROVED'),
});

export const switchSimulateRequestSchema = z.object({
  deficit_kg: z.number().optional(),
  moq_kg: z.number().optional(),
  ud_days: z.number().optional(),
  days_to_cutoff: z.number().optional(),
  air_freight_usd: z.number().optional(),
  mill_premium_usd: z.number().optional(),
  ud_fee_usd: z.number().optional(),
  partial_air_freight: z.boolean().optional(),
  tonnes: z.number().optional(),
  km: z.number().optional(),
});

export const buyingHouseSwitchSchema = z.object({
  feasible: z.boolean(),
  misses_cutoff: z.boolean(),
  mill_delivery_day: z.number(),
  below_moq: z.boolean(),
  deadstock_kg: z.number(),
  confidence_pct: z.number(),
  co2e_avoided_tonnes: z.number(),
  verdict: verdictSchema,
  directive: directiveSchema,
  privacy_masked: z.literal(true),
});

export const milpResultSchema = z.object({
  solver: z.string(),
  recommend_switch: z.boolean(),
  allocated_buffer_kg: z.number(),
  optimal_cost_usd: z.number(),
  baseline_air_cost_usd: z.number(),
});

export const factorySwitchSchema = z.object({
  feasible: z.boolean(),
  misses_cutoff: z.boolean(),
  mill_delivery_day: z.number(),
  below_moq: z.boolean(),
  deadstock_kg: z.number(),
  confidence_pct: z.number(),
  effective_air_freight_usd: z.number(),
  net_savings_usd: z.number(),
  co2e_avoided_tonnes: z.number(),
  verdict: verdictSchema,
  directive: directiveSchema,
  co2e_avoided_exact_tonnes: z.number().optional(),
  cutoff_boundary_note: z.string().optional(),
  milp: milpResultSchema,
});

export const switchDecisionSchema = z.object({
  id: z.string(),
  po_number: z.string(),
  inventory_revision: z.number(),
  deficit_kg: z.number(),
  moq_kg: z.number(),
  deadstock_kg: z.number(),
  reallocated_kg: z.number(),
  net_savings_usd: z.number(),
  co2e_avoided_exact_tonnes: z.number(),
  verdict: verdictSchema,
  directive: directiveSchema,
  status: z.string(),
  audit_hash: z.string(),
});

export const reallocateResponseSchema = z.object({
  status: z.literal('reallocated'),
  decision_id: z.string(),
  target_po_number: z.string(),
  reallocated_kg: z.number(),
  remaining_surplus_kg: z.number(),
  target_new_deficit_kg: z.number(),
  target_bom_readiness_pct: z.number(),
  audit_hash: z.string(),
});

export const switchSimulateResponseSchema = z.union([factorySwitchSchema, buyingHouseSwitchSchema]);

export const supplierScoreSchema = z.object({
  id: z.string(),
  name: z.string(),
  location: z.string(),
  specialty: z.string(),
  risk_score: z.number(),
  risk_level: z.enum(['critical', 'warning', 'healthy']),
  on_time_pct: z.number(),
  buyer_approved: z.boolean(),
  ud_lead_time_days: z.number(),
  moq_kg: z.number(),
  rule_based_fallback: z.boolean(),
  verdict: verdictSchema,
  directive: directiveSchema,
});

export const suppliersResponseSchema = z.object({
  model_engine: z.string(),
  model_artifact: z.string().nullable().optional(),
  data_source: z.string().optional(),
  metrics: z
    .object({
      sufficient: z.boolean(),
      total_rows: z.number(),
      holdout_precision: z.number().nullable().optional(),
      holdout_recall: z.number().nullable().optional(),
      holdout_f1: z.number().nullable().optional(),
      sufficiency_note: z.string().optional(),
    })
    .optional(),
  suppliers: z.array(supplierScoreSchema),
  feature_importance: z.array(
    z.object({
      feature: z.string(),
      weightPct: z.number(),
    }),
  ),
});

export const benchmarkLockedSchema = z.object({
  unlocked: z.literal(false),
  global_supplier_key: z.string(),
  contributing_factories: z.number(),
  required_k: z.number(),
  verdict: z.literal('PRIVACY_MASKED'),
  directive: z.literal('STOP'),
});

export const benchmarkUnlockedSchema = z.object({
  unlocked: z.literal(true),
  global_supplier_key: z.string(),
  contributing_factories: z.number(),
  required_k: z.number(),
  pooled_otif_pct_bucket: z.number(),
  verdict: z.literal('SUPPORTED_APPROVED'),
  directive: z.literal('PROCEED_AND_CITE'),
});

export const benchmarkResponseSchema = z.union([benchmarkLockedSchema, benchmarkUnlockedSchema]);

export const copilotQueryRequestSchema = z.object({
  query: z.string().min(1).max(500),
});

const copilotSqlSchema = z.object({
  template_name: z.string(),
  columns: z.array(z.string()),
  rows: z.array(z.array(z.union([z.string(), z.number()]))),
});

const copilotRagSchema = z.object({
  clause_id: z.string(),
  document_name: z.string(),
  page: z.number(),
  excerpt: z.string(),
  full_source_text: z.string(),
});

export const copilotSupportedSchema = z.object({
  verdict: z.literal('SUPPORTED_APPROVED'),
  directive: z.literal('PROCEED_AND_CITE'),
  summary: z.string(),
  sql: copilotSqlSchema,
  rag: copilotRagSchema.nullable(),
  redacted_pre_llm: z.boolean(),
});

export const approvalDraftSchema = z.object({
  id: z.string(),
  decision_id: z.string().nullable().optional(),
  title: z.string(),
  category: z.string(),
  po_number: z.string(),
  buyer_code: z.string(),
  recipient: z.string(),
  status: z.string(),
  subject: z.string(),
  body: z.string(),
  financial_summary: z.string(),
  requires_price_masking: z.boolean(),
  requires_md_approval: z.boolean(),
  version: z.number(),
  locked_at: z.string().nullable().optional(),
  audit_hash: z.string().nullable().optional(),
});

export const approvalListSchema = z.object({
  approvals: z.array(approvalDraftSchema),
});

export const draftGenerationSchema = z.object({
  decision_id: z.string(),
  audit_hash: z.string(),
  drafts: z.array(approvalDraftSchema),
});

export const copilotOutOfScopeSchema = z.object({
  verdict: z.literal('OUT_OF_SCOPE'),
  directive: z.literal('ASK_USER'),
  summary: z.string(),
  out_of_scope: z.literal(true),
  sql: copilotSqlSchema,
  rag: z.null(),
  redacted_pre_llm: z.boolean(),
});

export const copilotResponseSchema = z.union([copilotSupportedSchema, copilotOutOfScopeSchema]);

export const approvalDecideRequestSchema = z.object({
  status: z.string(),
});

export const approvalDecideResponseSchema = z.object({
  id: z.string(),
  status: z.string(),
  locked_at: z.string().nullable(),
  audit_hash: z.string(),
});

export type HealthResponse = z.infer<typeof healthSchema>;
export type ReadinessResponse = z.infer<typeof readinessSchema>;
export type DemoSwitchRequest = z.infer<typeof demoSwitchRequestSchema>;
export type DemoSwitchResponse = z.infer<typeof demoSwitchResponseSchema>;
export type DashboardResponse = z.infer<typeof dashboardSchema>;
export type FactoryPo = z.infer<typeof factoryPoSchema>;
export type BuyingHousePo = z.infer<typeof buyingHousePoSchema>;
export type BomResponse = z.infer<typeof bomResponseSchema>;
export type PoList = z.infer<typeof poListSchema>;
export type ChallanExtraction = z.infer<typeof challanExtractionSchema>;
export type ChallanExtractRequest = z.infer<typeof challanExtractRequestSchema>;
export type ChallanExtractResponse = z.infer<typeof challanExtractResponseSchema>;
export type ChallanUploadResponse = z.infer<typeof challanUploadResponseSchema>;
export type ChallanReviewResponse = z.infer<typeof challanReviewResponseSchema>;
export type ChallanCommitRequest = z.infer<typeof challanCommitRequestSchema>;
export type ChallanCommitResponse = z.infer<typeof challanCommitResponseSchema>;
export type SwitchDecision = z.infer<typeof switchDecisionSchema>;
export type ApprovalDraftApi = z.infer<typeof approvalDraftSchema>;
export type DemoResetResponse = z.infer<typeof demoResetSchema>;
export type SwitchSimulateRequest = z.infer<typeof switchSimulateRequestSchema>;
export type SwitchSimulateResponse = z.infer<typeof switchSimulateResponseSchema>;
export type SuppliersResponse = z.infer<typeof suppliersResponseSchema>;
export type BenchmarkResponse = z.infer<typeof benchmarkResponseSchema>;
export type CopilotResponse = z.infer<typeof copilotResponseSchema>;
export type ApprovalDecideResponse = z.infer<typeof approvalDecideResponseSchema>;

export function isBuyingHousePo(po: FactoryPo | BuyingHousePo): po is BuyingHousePo {
  return 'privacy_masked' in po && po.privacy_masked === true;
}

export function isBuyingHouseSwitch(
  result: SwitchSimulateResponse,
): result is z.infer<typeof buyingHouseSwitchSchema> {
  return 'privacy_masked' in result && result.privacy_masked === true;
}

export type { UserRole };
