export type GuardianVerdict =
  | 'PRIVACY_MASKED'
  | 'MATH_MISMATCH'
  | 'BLOCKED_CUTOFF'
  | 'NO_SHORTAGE'
  | 'NOT_ECONOMICAL'
  | 'INSUFFICIENT_HISTORY'
  | 'FEASIBLE_WITH_DEADSTOCK'
  | 'SUPPORTED_APPROVED'
  | 'OUT_OF_SCOPE';

export type GuardianDirective =
  | 'STOP'
  | 'HUMAN_FIX_REQUIRED'
  | 'ESCALATE_REVIEW'
  | 'PROCEED_WITH_REALLOCATION'
  | 'PROCEED_AND_CITE'
  | 'ASK_USER';

export function safeNumber(val: unknown, fallback = 0): number {
  const n = typeof val === 'number' ? val : Number(val);
  return Number.isFinite(n) ? Math.max(0, n) : fallback;
}

export function bomRequired(qty: number, gramsPerUnit: number, wastagePct: number): number {
  const q = safeNumber(qty);
  const g = safeNumber(gramsPerUnit);
  const w = safeNumber(wastagePct);
  if (q <= 0 || g <= 0) return 0;
  return Math.round((q * g * (1 + w / 100)) / 1000);
}

export function deficit(required: number, free: number): number {
  return Math.max(0, Math.round(safeNumber(required) - safeNumber(free)));
}

export function switchNetSavings(airFreight: number, millPremium: number, udFee: number): number {
  const af = safeNumber(airFreight);
  const mp = safeNumber(millPremium);
  const ud = safeNumber(udFee);
  return Math.round(af - mp - ud);
}

export interface FeasibilityResult {
  feasible: boolean;
  missesCutoff: boolean;
  millDeliveryDay: number;
  belowMoq: boolean;
  deadstockKg: number;
  confidencePct: number;
  verdict: GuardianVerdict;
  directive: GuardianDirective;
}

export function feasibility(
  udDays: number,
  daysToCutoff: number,
  deficitKg: number,
  moq: number,
  millLeadDays = 2
): FeasibilityResult {
  const ud = safeNumber(udDays);
  const cutoff = safeNumber(daysToCutoff);
  const def = safeNumber(deficitKg);
  const minOrder = safeNumber(moq);
  const lead = safeNumber(millLeadDays, 2);

  const millDeliveryDay = ud + lead;
  const missesCutoff = millDeliveryDay > cutoff;
  const belowMoq = def > 0 && def < minOrder;
  const deadstockKg = belowMoq ? Math.round(minOrder - def) : 0;
  const bufferDays = cutoff - millDeliveryDay;

  let confidencePct = 92;
  if (missesCutoff) {
    confidencePct = 14;
  } else if (bufferDays <= 1) {
    confidencePct = 71;
  } else if (bufferDays <= 3) {
    confidencePct = 84;
  }

  let verdict: GuardianVerdict = 'SUPPORTED_APPROVED';
  let directive: GuardianDirective = 'PROCEED_AND_CITE';
  if (missesCutoff) {
    verdict = 'BLOCKED_CUTOFF';
    directive = 'STOP';
  } else if (belowMoq) {
    verdict = 'FEASIBLE_WITH_DEADSTOCK';
    directive = 'PROCEED_WITH_REALLOCATION';
  }

  return {
    feasible: !missesCutoff,
    missesCutoff,
    millDeliveryDay,
    belowMoq,
    deadstockKg,
    confidencePct,
    verdict,
    directive,
  };
}

export function co2eAvoided(tonnes: number, km: number): number {
  const t = safeNumber(tonnes);
  const d = safeNumber(km);
  if (t <= 0 || d <= 0) return 0;
  return (t * d * (602 - 14)) / 1_000_000;
}

export function formatCurrency(amount: number): string {
  if (!Number.isFinite(amount)) return '$0';
  const sign = amount < 0 ? '-' : '';
  return `${sign}$${Math.abs(Math.round(amount)).toLocaleString('en-US')}`;
}

export function normalizeBanglaNumerals(input: string): string {
  const map: Record<string, string> = {
    '০': '0',
    '১': '1',
    '২': '2',
    '৩': '3',
    '৪': '4',
    '৫': '5',
    '৬': '6',
    '৭': '7',
    '৮': '8',
    '৯': '9',
  };
  return input
    .normalize('NFKC')
    .replace(/[০-৯]/g, (ch) => map[ch] ?? ch)
    .replace(/(?<=\d),(?=\d)/g, '')
    .trim();
}
