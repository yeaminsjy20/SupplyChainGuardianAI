export type Language = 'en' | 'bn';
export type UserRole = 'Merchandiser' | 'Factory MD' | 'Buying House';

export interface TranslationDict {
  appName: string;
  simBadge: string;
  liveBadge: string;
  resetShort: string;
  footerDisclaimer: string;
  footerRight: string;
  factoryLabel: string;
  searchPlaceholder: string;
  notificationsTitle: string;
  roleLabel: string;
  roles: Record<UserRole, string>;
  hiddenPrivacy: string;
  nav: {
    dashboard: string;
    pos: string;
    bom: string;
    suppliers: string;
    switch: string;
    ocr: string;
    copilot: string;
    approvals: string;
    apiDocs: string;
  };
  pageTitles: {
    dashboard: string;
    pos: string;
    bom: string;
    suppliers: string;
    switch: string;
    ocr: string;
    copilot: string;
    approvals: string;
    apiDocs: string;
  };
  kpis: {
    activePos: string;
    airFreightRisk: string;
    otif: string;
    yarnDeficit: string;
    latency: string;
  };
  buttons: {
    viewAllPos: string;
    openSwitchSimulator: string;
    reviewAtRiskPos: string;
    viewBomMrp: string;
    generateApprovalDrafts: string;
    dismiss: string;
    review: string;
    generateApprovals: string;
    verifyLedger: string;
    approve: string;
    reject: string;
    requestChanges: string;
    viewSource: string;
    reset: string;
    collapse: string;
  };
  common: {
    target: string;
    critical: string;
    warning: string;
    healthy: string;
    daysLeft: string;
    buyerCode: string;
  };
}

export const i18n: Record<Language, TranslationDict> = {
  en: {
    appName: 'SupplyChain Guardian AI',
    simBadge: 'Simulated demo data',
    liveBadge: 'Live FastAPI Connected',
    resetShort: 'Reset',
    footerDisclaimer: 'All figures are illustrative. Demo data is simulated.',
    footerRight: 'Aethermind 2026 (BUCC) · Track 2.5 Demo',
    factoryLabel: 'Gazipur Knit Ltd. (demo)',
    searchPlaceholder: 'Search PO #, buyer code, or mill...',
    notificationsTitle: 'Alerts',
    roleLabel: 'Active Role',
    roles: {
      Merchandiser: 'Merchandiser',
      'Factory MD': 'Factory MD',
      'Buying House': 'Buying House',
    },
    hiddenPrivacy: 'Hidden by factory privacy policy',
    nav: {
      dashboard: 'Dashboard',
      pos: 'Active POs',
      bom: 'BOM & Stock',
      suppliers: 'Supplier Risk',
      switch: 'Switch Optimizer',
      ocr: 'Challan OCR',
      copilot: 'AI Copilot',
      approvals: 'Approvals',
      apiDocs: 'API Docs',
    },
    pageTitles: {
      dashboard: 'Dashboard',
      pos: 'Active Purchase Orders',
      bom: 'BOM & Stock Ledger — PO #409',
      suppliers: 'Supplier Risk Intelligence',
      switch: 'Mill Switch & Air-Freight Optimizer',
      ocr: 'Challan Intake & OCR Verification',
      copilot: 'SQL & Contract RAG Copilot',
      approvals: 'Human-in-the-Loop Approvals',
      apiDocs: 'REST API Documentation',
    },
    kpis: {
      activePos: 'Active POs',
      airFreightRisk: 'Air-Freight $ at Risk',
      otif: 'OTIF (12-Wk)',
      yarnDeficit: 'Yarn Deficit (PO #409)',
      latency: 'Risk-to-Decision Latency',
    },
    buttons: {
      viewAllPos: 'View all POs',
      openSwitchSimulator: 'Open Switch Simulator',
      reviewAtRiskPos: 'Review at-risk POs',
      viewBomMrp: 'View BOM & MRP',
      generateApprovalDrafts: 'Generate approval drafts',
      dismiss: 'Dismiss',
      review: 'Review',
      generateApprovals: 'Generate approval drafts',
      verifyLedger: 'Verify & update stock ledger',
      approve: 'Approve',
      reject: 'Reject',
      requestChanges: 'Request changes',
      viewSource: 'View source',
      reset: 'Reset defaults',
      collapse: 'Collapse sidebar',
    },
    common: {
      target: 'Target',
      critical: 'Critical',
      warning: 'Warning',
      healthy: 'On Track',
      daysLeft: 'days left',
      buyerCode: 'Buyer Code',
    },
  },
  bn: {
    appName: 'সাপ্লাইচেইন গার্ডিয়ান এআই',
    simBadge: 'সিমুলেটেড ডেমো ডেটা',
    liveBadge: 'লাইভ এপিআই সংযুক্ত',
    resetShort: 'রিসেট',
    footerDisclaimer: 'সব পরিসংখ্যান দৃষ্টান্তমূলক। ডেমো ডেটা সিমুলেটেড।',
    footerRight: 'অ্যাথারমাইন্ড ২০২৬ (বিইউসিসি) · ট্র্যাক ২.৫ ডেমো',
    factoryLabel: 'গাজীপুর নিট লিমিটেড (ডেমো)',
    searchPlaceholder: 'পিও #, বায়ার কোড বা মিল খুঁজুন...',
    notificationsTitle: 'সতর্কতা',
    roleLabel: 'বর্তমান ভূমিকা',
    roles: {
      Merchandiser: 'মার্চেন্ডাইজার',
      'Factory MD': 'ফ্যাক্টরি এমডি',
      'Buying House': 'বায়িং হাউস',
    },
    hiddenPrivacy: 'ফ্যাক্টরি গোপনীয়তা নীতি দ্বারা গোপনকৃত',
    nav: {
      dashboard: 'ড্যাশবোর্ড',
      pos: 'সক্রিয় পিও',
      bom: 'বিওএম ও স্টক',
      suppliers: 'সরবরাহকারী ঝুঁকি',
      switch: 'সুইচ অপটিমাইজার',
      ocr: 'চালান ওসিআর',
      copilot: 'এআই কোপাইলট',
      approvals: 'অনুমোদন',
      apiDocs: 'এপিআই ডক্স',
    },
    pageTitles: {
      dashboard: 'ড্যাশবোর্ড',
      pos: 'সক্রিয় পারচেজ অর্ডার',
      bom: 'বিওএম ও স্টক — পিও #৪০৯',
      suppliers: 'সরবরাহকারী ঝুঁকি বিশ্লেষণ',
      switch: 'মিল সুইচ ও এয়ার-ফ্রেইট অপটিমাইজার',
      ocr: 'চালান ওসিআর যাচাইকরণ',
      copilot: 'এসকিউএল ও কন্ট্রাক্ট কোপাইলট',
      approvals: 'ম্যানেজার অনুমোদন ও অডিট লগ',
      apiDocs: 'রেস্ট এপিআই ডকুমেন্টেশন',
    },
    kpis: {
      activePos: 'সক্রিয় পিও',
      airFreightRisk: 'এয়ার-ফ্রেইট ঝুঁকি ($)',
      otif: 'ওটিআইএফ (১২ সপ্তাহ)',
      yarnDeficit: 'সুতা ঘাটতি (পিও #৪০৯)',
      latency: 'ঝুঁকি-থেকে-সিদ্ধান্ত সময়',
    },
    buttons: {
      viewAllPos: 'সব পিও দেখুন',
      openSwitchSimulator: 'সুইচ সিমুলেটর খুলুন',
      reviewAtRiskPos: 'ঝুঁকিপূর্ণ পিও দেখুন',
      viewBomMrp: 'বিওএম ও এমআরপি দেখুন',
      generateApprovalDrafts: 'অনুমোদনের খসড়া তৈরি করুন',
      dismiss: 'বাতিল করুন',
      review: 'পর্যালোচনা',
      generateApprovals: 'অনুমোদনের খসড়া তৈরি করুন',
      verifyLedger: 'যাচাই ও স্টক লেজার আপডেট',
      approve: 'অনুমোদন',
      reject: 'প্রত্যাখ্যান',
      requestChanges: 'পরিবর্তন অনুরোধ',
      viewSource: 'উৎস দেখুন',
      reset: 'রিসেট',
      collapse: 'সাইডবার ছোট করুন',
    },
    common: {
      target: 'লক্ষ্য',
      critical: 'সংকটজনক',
      warning: 'সতর্কতা',
      healthy: 'স্বাভাবিক',
      daysLeft: 'দিন বাকি',
      buyerCode: 'বায়ার কোড',
    },
  },
};
