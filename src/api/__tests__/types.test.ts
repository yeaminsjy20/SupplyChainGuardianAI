import { describe, expect, it } from 'vitest';
import {
  buyingHousePoSchema,
  challanCommitResponseSchema,
  factoryPoSchema,
} from '../types';

const liveCommit = {
  status: 'committed',
  challan_id: 'ch-1',
  challan_no: 'CH-TEST-001',
  po_number: 'PO #409',
  unit: 'kg',
  required_kg: 2200,
  on_hand_kg: 2600,
  free_kg: 2000,
  new_deficit_kg: 200,
  bom_readiness_pct: 91,
  audit_hash: 'a'.repeat(64),
  verdict: 'SUPPORTED_APPROVED',
};

describe('API response contracts at 80921db', () => {
  it('accepts the live challan commit response', () => {
    const parsed = challanCommitResponseSchema.parse(liveCommit);
    expect(parsed.new_deficit_kg).toBe(200);
    expect(parsed.audit_hash).toHaveLength(64);
  });

  it('rejects a commit response that is missing the deficit', () => {
    const { new_deficit_kg: _ignored, ...withoutDeficit } = liveCommit;
    expect(challanCommitResponseSchema.safeParse(withoutDeficit).success).toBe(false);
  });

  it('keeps Buying House purchase orders free of price fields', () => {
    const buyingHousePo = {
      id: 'po-409',
      po_number: 'PO #409',
      buyer_code: 'Buyer-EU-07',
      style: '10,000 T-shirts',
      qty: 10000,
      etd: '2026-12-13',
      days_to_cutoff: 9,
      vessel_name: 'MV Chattogram Express V.14',
      bom_readiness_pct: 36,
      status: 'At Risk',
      risk: 'critical',
      supplier_name: 'Supplier B (Gazipur)',
      notes: 'demo',
      privacy_masked: true,
    };
    expect(buyingHousePoSchema.parse(buyingHousePo).privacy_masked).toBe(true);
    expect(
      factoryPoSchema.safeParse({
        ...buyingHousePo,
        unit_price_usd: 4.85,
      }).success,
    ).toBe(false);
  });
});
