export interface ChallanSample {
  id: string;
  label: string;
  badge: string;
  challanNo: string;
  dateText: string;
  supplierBangla: string;
  supplierEnglish: string;
  poRef: string;
  materialBangla: string;
  materialEnglish: string;
  banglaQtyRaw: string;
  normalizedQty: number;
  unit: string;
  banglaUnitPriceRaw: string;
  unitPriceUsd: number;
  banglaTotalRaw: string;
  extractedTotalUsd: number;
  expectedPass: boolean;
  notes: string;
}

export const CHALLAN_SAMPLES: ChallanSample[] = [
  {
    id: 'challan-pass',
    label: 'Sample 1: Supplier B Yarn (Pass)',
    badge: 'Math Pass',
    challanNo: 'CH-2026-0842',
    dateText: '০৪/১২/২০২৬',
    supplierBangla: 'সাপ্লায়ার বি (গাজীপুর স্পিনিং)',
    supplierEnglish: 'Supplier B (Gazipur)',
    poRef: 'PO #409',
    materialBangla: 'কম্বড কটন সুতা (৩০এস · ১৮০ জিএসএম)',
    materialEnglish: 'Combed Cotton Yarn (30s · 180 GSM)',
    banglaQtyRaw: '১২০০ কেজি',
    normalizedQty: 1200,
    unit: 'kg',
    banglaUnitPriceRaw: '$৩.২০',
    unitPriceUsd: 3.2,
    banglaTotalRaw: '$৩,৮৪০.০০',
    extractedTotalUsd: 3840,
    expectedPass: true,
    notes: 'Bangla numerals ১২০০ normalized to 1200; 1200 × $3.20 = $3,840.00 verified.',
  },
  {
    id: 'challan-fail',
    label: 'Sample 2: Mill C Reserve Slip (Mismatch)',
    badge: 'Math Fail',
    challanNo: 'CH-2026-0849',
    dateText: '০৪/১২/২০২৬',
    supplierBangla: 'মিল সি (সাভার ইপিজেড)',
    supplierEnglish: 'Mill C (Savar EPZ)',
    poRef: 'PO #409',
    materialBangla: 'কম্বড কটন সুতা (৩০এস ব্যাকআপ)',
    materialEnglish: 'Combed Cotton Yarn (30s Backup)',
    banglaQtyRaw: '৮৫০ কেজি',
    normalizedQty: 850,
    unit: 'kg',
    banglaUnitPriceRaw: '$৩.৪৫',
    unitPriceUsd: 3.45,
    banglaTotalRaw: '$৩,১৮০.০০',
    extractedTotalUsd: 3180,
    expectedPass: false,
    notes: 'Extracted total ($3,180.00) does not match qty × unit_price ($2,932.50). Correct total before ledger commit.',
  },
  {
    id: 'challan-trim',
    label: 'Sample 3: Dyeing House D Trim (Pass)',
    badge: 'Math Pass',
    challanNo: 'CH-2026-0855',
    dateText: '০৩/১২/২০২৬',
    supplierBangla: 'ডাইং হাউস ডি (আশুলিয়া)',
    supplierEnglish: 'Dyeing House D (Ashulia)',
    poRef: 'PO #412',
    materialBangla: 'রিব কলার ট্রিম (নেভি ব্লু)',
    materialEnglish: 'Rib Collar Trim (Navy Blue)',
    banglaQtyRaw: '৫০০০ পিস',
    normalizedQty: 5000,
    unit: 'pcs',
    banglaUnitPriceRaw: '$০.১৪',
    unitPriceUsd: 0.14,
    banglaTotalRaw: '$৭০০.০০',
    extractedTotalUsd: 700,
    expectedPass: true,
    notes: 'Bangla numerals ৫০০০ normalized to 5000; 5000 × $0.14 = $700.00 verified.',
  },
];
