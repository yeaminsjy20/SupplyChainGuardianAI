export function bomRequired(qty: number, gramsPerUnit: number, wastagePct: number): number {
  if (qty <= 0 || gramsPerUnit <= 0) return 0;
  return Math.round((qty * gramsPerUnit * (1 + Math.max(0, wastagePct) / 100)) / 1000);
}

export function deficit(required: number, free: number): number {
  return Math.max(0, Math.round(required - free));
}

export function switchNetSavings(airFreight: number, millPremium: number, udFee: number): number {
  return Math.round(airFreight - millPremium - udFee);
}

export interface FeasibilityResult {
  feasible: boolean;
  missesCutoff: boolean;
  belowMoq: boolean;
  deadstockKg: number;
  confidencePct: number;
}

export function feasibility(
  udDays: number,
  daysToCutoff: number,
  deficitKg: number,
  moq: number
): FeasibilityResult {
  const missesCutoff = udDays > daysToCutoff;
  const belowMoq = deficitKg > 0 && deficitKg < moq;
  const deadstockKg = belowMoq ? Math.round(moq - deficitKg) : 0;
  const bufferDays = daysToCutoff - udDays;

  let confidencePct = 92;
  if (missesCutoff) {
    confidencePct = 14;
  } else if (bufferDays <= 2) {
    confidencePct = 71;
  } else if (bufferDays <= 4) {
    confidencePct = 84;
  }

  return {
    feasible: !missesCutoff,
    missesCutoff,
    belowMoq,
    deadstockKg,
    confidencePct,
  };
}

export function co2eAvoided(tonnes: number, km: number): number {
  if (tonnes <= 0 || km <= 0) return 0;
  return (tonnes * km * (602 - 14)) / 1_000_000;
}

export function formatCurrency(amount: number): string {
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
  return input.replace(/[০-৯]/g, (ch) => map[ch] ?? ch);
}
