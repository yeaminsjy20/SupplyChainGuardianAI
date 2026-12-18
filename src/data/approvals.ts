export type ApprovalStatus =
  | 'Pending'
  | 'Submitted for MD'
  | 'Approved'
  | 'Rejected'
  | 'Changes Requested';

export interface ApprovalDraft {
  id: string;
  title: string;
  category: 'Buyer Mill-Waiver' | 'UD Amendment' | 'Supplier PO';
  poNumber: string;
  buyerCode: string;
  recipient: string;
  status: ApprovalStatus;
  subject: string;
  body: string;
  financialSummary: string;
  buyingHouseSummary: string;
  requiresPriceMasking: boolean;
  requiresMdApproval: boolean;
  lockedAt?: string;
}

export interface AuditLogEntry {
  id: string;
  timestamp: string;
  actorRole: string;
  action: string;
  target: string;
  entryHash?: string;
}

export const INITIAL_APPROVAL_DRAFTS: ApprovalDraft[] = [
  {
    id: 'apr-waiver',
    title: 'Buyer Mill-Waiver Request',
    category: 'Buyer Mill-Waiver',
    poNumber: 'PO #409',
    buyerCode: 'Buyer-EU-07',
    recipient: 'Sourcing Desk — Buyer-EU-07',
    status: 'Pending',
    subject: 'Mill Substitution Waiver Request — PO #409 (10,000 T-shirts, 180 GSM)',
    body: `Dear Buyer-EU-07 Sourcing Team,

To protect the Chattogram vessel cut-off in 9 days for PO #409 (10,000 T-shirts, 180 GSM), Gazipur Knit Ltd. requests formal mill-waiver confirmation under Master Agreement §4.1 to source the 1,400 kg 30s combed cotton yarn shortfall from pre-approved backup Mill C (Savar EPZ).

- Quality spec: Identical 30s Combed Cotton, 180 GSM, OEKO-TEX Standard 100
- ETD impact: Zero delay (avoids projected +5d Supplier B slip and air freight)

Please confirm waiver approval so our compliance team can finalize the UD amendment.`,
    financialSummary: 'Protects $28,000 air-freight exposure; zero unit price change to buyer.',
    buyingHouseSummary: 'Zero unit price change to buyer; vessel cut-off protected.',
    requiresPriceMasking: false,
    requiresMdApproval: false,
  },
  {
    id: 'apr-ud',
    title: 'BGMEA UD Amendment Filing',
    category: 'UD Amendment',
    poNumber: 'PO #409',
    buyerCode: 'Buyer-EU-07',
    recipient: 'BGMEA UD Desk / Commercial Compliance',
    status: 'Pending',
    subject: 'UD Amendment — LC-BD-EU07-8841 Yarn Allocation Transfer (Mill C)',
    body: `Commercial Compliance Filing Summary:

- Master LC: LC-BD-EU07-8841 (Buyer-EU-07)
- PO Reference: PO #409 (10,000 pcs 180 GSM T-Shirt)
- Amendment: Reallocate 1,500 kg (1,400 kg deficit + 100 kg MOQ buffer) 30s Combed Cotton Yarn from Supplier B to Mill C (Savar EPZ)
- Processing Window: 2 days (completes 7 days ahead of Chattogram vessel cut-off)
- Statutory Fee: $350`,
    financialSummary: 'UD amendment fee: $350 · Processing window: 2 days.',
    buyingHouseSummary: 'Hidden by factory privacy policy.',
    requiresPriceMasking: true,
    requiresMdApproval: true,
  },
  {
    id: 'apr-po',
    title: 'Mill C Purchase Order #409-R',
    category: 'Supplier PO',
    poNumber: 'PO #409',
    buyerCode: 'Buyer-EU-07',
    recipient: 'Mill C (Savar EPZ) — Sales Desk',
    status: 'Pending',
    subject: 'Urgent Yarn PO #409-R — 1,500 kg 30s Combed Cotton (MOQ Lot)',
    body: `Purchase Order Draft — Gazipur Knit Ltd.

- Supplier: Mill C (Savar EPZ) — Buyer-Approved
- Item: 30s Combed Cotton Yarn (180 GSM Spec)
- Quantity: 1,500 kg (covers 1,400 kg PO #409 deficit; Mill C MOQ 1,500 kg)
- Mill Premium vs baseline: +$1,850 total lot
- Delivery SLA: 48 hours post-UD confirmation to Gazipur Knit Store A
- Net factory savings vs air freight: $25,800`,
    financialSummary: 'Mill C premium +$1,850 + UD $350 vs $28,000 air freight = $25,800 net savings.',
    buyingHouseSummary: 'Hidden by factory privacy policy.',
    requiresPriceMasking: true,
    requiresMdApproval: true,
  },
];

export const INITIAL_AUDIT_LOG: AuditLogEntry[] = [
  {
    id: 'log-1',
    timestamp: '2026-12-04 14:40',
    actorRole: 'System (Simulator)',
    action: 'Drafts generated',
    target: 'PO #409 Mill C Switch Package (3 drafts queued for human sign-off)',
    entryHash: '9f86d081884c7d65',
  },
];
