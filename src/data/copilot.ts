import type { GuardianDirective, GuardianVerdict } from '../lib/calc';

export interface CopilotSqlCard {
  templateName: string;
  columns: string[];
  rows: (string | number)[][];
}

export interface CopilotRagCard {
  clauseId: string;
  documentName: string;
  page: number;
  excerpt: string;
  fullSourceText: string;
}

export interface CopilotResponsePayload {
  summary: string;
  buyingHouseSummary?: string;
  verdict: GuardianVerdict;
  directive: GuardianDirective;
  sql: CopilotSqlCard;
  rag: CopilotRagCard;
  outOfScope?: boolean;
}

export const SUGGESTED_PROMPTS = [
  'What is the yarn deficit for PO #409?',
  'What is Supplier B on-time rate?',
  'What penalty applies if we miss the cut-off?',
  'When is the LC expiry date for Buyer-EU-07?',
];

export function matchCopilotAnswer(query: string, liveDeficitKg = 1400): CopilotResponsePayload {
  const q = query.toLowerCase();

  if (q.includes('409') || q.includes('deficit') || q.includes('yarn')) {
    const freeKg = Math.max(0, 2200 - liveDeficitKg);
    return {
      summary: `PO #409 (10,000 T-shirts, Buyer-EU-07) requires 2,200 kg of 30s combed cotton yarn (~220 g/shirt incl. 10% wastage). Only ${freeKg.toLocaleString()} kg is unallocated free stock, creating a ${liveDeficitKg.toLocaleString()} kg deficit with vessel cut-off in 9 days.`,
      buyingHouseSummary: `PO #409 (10,000 T-shirts, Buyer-EU-07) has a ${liveDeficitKg.toLocaleString()} kg yarn shortfall with vessel cut-off in 9 days; Mill C backup allocation is eligible under §4.1.`,
      verdict: 'SUPPORTED_APPROVED',
      directive: 'PROCEED_AND_CITE',
      sql: {
        templateName: 'bom_deficit_by_po',
        columns: ['PO #', 'Material', 'Required (kg)', 'Free (kg)', 'Deficit (kg)'],
        rows: [
          ['PO #409', 'Combed Cotton Yarn 30s', 2200, freeKg, liveDeficitKg],
          ['PO #409', 'Zipper #5 Nylon (pcs)', 10200, 10300, 0],
        ],
      },
      rag: {
        clauseId: '§4.1 — Approved Mill Roster',
        documentName: 'Buyer-EU-07_Master_Supply_Agreement_2026.pdf',
        page: 11,
        excerpt:
          'Secondary sourcing from pre-approved Tier-1 mills (including Mill C, Savar EPZ) is permitted upon written Merchandising Waiver and UD amendment prior to vessel cut-off.',
        fullSourceText:
          'Section 4.1 (Approved Mill Roster & Emergency Substitution): Factory may divert up to 100% of remaining yarn volume to a pre-vetted buyer-approved reserve mill (Mill C, Savar EPZ) provided a signed Mill-Waiver notice and BGMEA Utilization Declaration (UD) amendment are filed at least 48 hours prior to Chattogram CFS gate-in.',
      },
    };
  }

  if (q.includes('supplier b') || q.includes('on-time') || q.includes('on time') || q.includes('otif')) {
    return {
      summary:
        'Supplier B (Gazipur) currently has a 33% on-time rate across its last 6 deliveries (4 of last 6 deliveries late), carrying a 0.84 risk score and a +5 day projected slippage.',
      verdict: 'SUPPORTED_APPROVED',
      directive: 'PROCEED_AND_CITE',
      sql: {
        templateName: 'supplier_otif_last_6',
        columns: ['Supplier', 'On-Time Rate', 'Late (Last 6)', 'Risk Score', 'Proj. Slip'],
        rows: [
          ['Supplier B (Gazipur)', '33%', '4 / 6', '0.84 (Critical)', '+5 days'],
          ['Mill C (Approved)', '96%', '0 / 8', '0.19 (Healthy)', '0 days'],
        ],
      },
      rag: {
        clauseId: '§5.4 — Supplier Delay Notification',
        documentName: 'Gazipur_Knit_Vendor_SLA_2026.pdf',
        page: 7,
        excerpt:
          'Suppliers exceeding 2 consecutive late challans trigger automatic risk escalation and alternate mill allocation review.',
        fullSourceText:
          'Section 5.4 (Vendor SLA Escalation): Any nominated yarn spinner logging more than two late deliveries within a rolling six-lot window is classified High Risk (score >= 0.75), authorizing Gazipur Knit Ltd. to reallocate open PO balances to a pre-approved backup spinner without penalty.',
      },
    };
  }

  if (q.includes('penalty') || q.includes('cut-off') || q.includes('cutoff') || q.includes('miss')) {
    return {
      summary:
        'Missing the Buyer-EU-07 Chattogram vessel cut-off triggers §7.2 liquidated damages of 2% per day on late PO value after a 48-hour grace period, or forces an estimated $28,000 emergency air-freight dispatch.',
      buyingHouseSummary:
        'Missing the Buyer-EU-07 Chattogram vessel cut-off triggers §7.2 liquidated damages of 2% per day after a 48-hour grace period (factory freight cost breakdown masked).',
      verdict: 'SUPPORTED_APPROVED',
      directive: 'PROCEED_AND_CITE',
      sql: {
        templateName: 'po_cutoff_penalty_exposure',
        columns: ['PO #', 'Buyer Code', 'Cut-Off', 'Air-Freight Exposure', 'PO #409 Deficit'],
        rows: [['PO #409', 'Buyer-EU-07', '9 days', '$28,000', `${liveDeficitKg.toLocaleString()} kg`]],
      },
      rag: {
        clauseId: '§7.2 — Liquidated Damages',
        documentName: 'Buyer-EU-07_Master_Supply_Agreement_2026.pdf',
        page: 18,
        excerpt:
          '2% per day liquidated damages apply on delayed shipment value after a 48-hour grace period past contracted ETD / vessel cut-off.',
        fullSourceText:
          'Section 7.2 (Late Delivery & Liquidated Damages): Should Seller fail to deliver goods at Chattogram CFS prior to the booked vessel cut-off, a 48-hour grace period shall apply. Thereafter, Buyer-EU-07 may deduct liquidated damages of 2.0% of the delayed PO invoice value per calendar day (capped at 10%), unless Seller elects prepaid air-freight at Seller expense.',
      },
    };
  }

  if (q.includes('lc') || q.includes('expiry') || q.includes('credit')) {
    return {
      summary:
        'Master LC #LC-BD-EU07-8841 for Buyer-EU-07 (covering PO #409 and PO #412) expires on 2026-12-23 (19 days remaining; latest shipment date 2026-12-16). Switching to Mill C keeps shipment inside the LC validity window.',
      verdict: 'SUPPORTED_APPROVED',
      directive: 'PROCEED_AND_CITE',
      sql: {
        templateName: 'lc_validity_schedule',
        columns: ['LC Reference', 'Buyer Code', 'Latest Ship Date', 'LC Expiry', 'Buffer'],
        rows: [['LC-BD-EU07-8841', 'Buyer-EU-07', '2026-12-16', '2026-12-23', '19 days']],
      },
      rag: {
        clauseId: '§3.3 — Back-to-Back LC & UD Window',
        documentName: 'LC_BD_EU07_8841_Terms.pdf',
        page: 4,
        excerpt:
          'UD amendments for domestic approved mill substitution must complete 48h before latest shipment date to preserve back-to-back LC negotiation.',
        fullSourceText:
          'Section 3.3 (LC & Utilization Declaration Alignment): Back-to-back yarn procurement under LC-BD-EU07-8841 permits domestic Mill C substitution via BGMEA UD Amendment (2-day turnaround). Shipment must clear port gate-in on or before 2026-12-16 to prevent LC discrepancy fees.',
      },
    };
  }

  return {
    summary:
      'That question is outside verified scope. Guardian Copilot answers questions on PO #409 yarn deficit, Supplier B on-time rate, cut-off delay penalties (§7.2), and Buyer-EU-07 LC expiry without hallucinating.',
    verdict: 'OUT_OF_SCOPE',
    directive: 'ASK_USER',
    outOfScope: true,
    sql: {
      templateName: 'out_of_scope_guardrail',
      columns: ['Supported Scope', 'Example Query'],
      rows: [
        ['PO #409 Deficit', 'What is the yarn deficit for PO #409?'],
        ['Supplier Reliability', 'What is Supplier B on-time rate?'],
        ['Contract Penalty', 'What penalty applies if we miss the cut-off?'],
        ['LC Terms', 'When is the LC expiry date for Buyer-EU-07?'],
      ],
    },
    rag: {
      clauseId: 'Guardrail — Out-of-Scope Refusal',
      documentName: 'Guardian_Policy_Spec.md',
      page: 1,
      excerpt:
        'Unrecognized queries return a deterministic OUT_OF_SCOPE refusal rather than hallucinating figures.',
      fullSourceText:
        'Deterministic Guardrail: Parameterized read-only SQL templates and ChromaDB contract citations are enforced for PO #409, Supplier B, §7.2 penalties, and LC-BD-EU07-8841.',
    },
  };
}
