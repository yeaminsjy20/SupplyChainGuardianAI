import { describe, expect, it } from 'vitest';
import {
  bomRequired,
  co2eAvoided,
  deficit,
  feasibility,
  formatCurrency,
  normalizeBanglaNumerals,
  safeNumber,
  switchNetSavings,
} from '../calc';

describe('calc.ts deterministic supply-chain engine', () => {
  it('computes PO #409 yarn requirement and deficit accurately', () => {
    expect(bomRequired(10000, 200, 10)).toBe(2200);
    expect(bomRequired(10000, 200, 15)).toBe(2300);
    expect(deficit(2200, 800)).toBe(1400);
  });

  it('blocks cut-off infeasibility when udDays + millLeadDays > daysToCutoff (8+2=10 > 9)', () => {
    const res = feasibility(8, 9, 1400, 1500);
    expect(res.millDeliveryDay).toBe(10);
    expect(res.missesCutoff).toBe(true);
    expect(res.feasible).toBe(false);
    expect(res.verdict).toBe('BLOCKED_CUTOFF');
    expect(res.directive).toBe('STOP');
    expect(res.confidencePct).toBe(14);
  });

  it('flags FEASIBLE_WITH_DEADSTOCK when deficit < MOQ and cut-off is met', () => {
    const res = feasibility(2, 9, 1400, 1500);
    expect(res.feasible).toBe(true);
    expect(res.millDeliveryDay).toBe(4);
    expect(res.belowMoq).toBe(true);
    expect(res.deadstockKg).toBe(100);
    expect(res.verdict).toBe('FEASIBLE_WITH_DEADSTOCK');
    expect(res.directive).toBe('PROCEED_WITH_REALLOCATION');
  });

  it('normalizes Bangla numerals and grouping commas', () => {
    expect(normalizeBanglaNumerals('১২০০')).toBe('1200');
    expect(normalizeBanglaNumerals('৩,৮৪০.০০')).toBe('3840.00');
  });

  it('sanitizes NaN/negative values without producing $NaN', () => {
    expect(safeNumber(NaN)).toBe(0);
    expect(safeNumber(-50)).toBe(0);
    expect(formatCurrency(NaN)).toBe('$0');
    expect(switchNetSavings(28000, 1850, 350)).toBe(25800);
    expect(co2eAvoided(2.5, 7500)).toBeCloseTo(11.025, 2);
  });
});
