import type { RiskLevel } from './pos';

export interface AlertItem {
  id: string;
  severity: RiskLevel;
  poNumber: string;
  buyerCode: string;
  title: string;
  cause: string;
  buyingHouseCause: string;
  exposureUsd: number;
  targetRoute: string;
  timestamp: string;
}

export const CRITICAL_ALERTS: AlertItem[] = [
  {
    id: 'alt-1',
    severity: 'critical',
    poNumber: 'PO #409',
    buyerCode: 'Buyer-EU-07',
    title: '1,400 kg Combed Yarn Deficit · Cut-off in 9d',
    cause: 'Supplier B projected +5d late; unlogged paper challans hid 800 kg true free balance.',
    buyingHouseCause:
      'Supplier B projected +5d late; Mill C reserve substitution ready to protect Chattogram cut-off.',
    exposureUsd: 28000,
    targetRoute: '/switch',
    timestamp: '12 mins ago',
  },
  {
    id: 'alt-2',
    severity: 'critical',
    poNumber: 'PO #412',
    buyerCode: 'Buyer-EU-07',
    title: 'Collar Rib Dyeing Slippage · Cut-off in 11d',
    cause: 'Supplier B late on piqué yarn batch; potential $19,500 partial air-freight exposure.',
    buyingHouseCause:
      'Supplier B late on piqué yarn batch; ETD buffer under watch (factory cost details masked).',
    exposureUsd: 19500,
    targetRoute: '/pos',
    timestamp: '48 mins ago',
  },
  {
    id: 'alt-3',
    severity: 'warning',
    poNumber: 'PO #415',
    buyerCode: 'Buyer-UK-03',
    title: 'New Dyeing House Fallback Triggered',
    cause: 'Dyeing House D (<60 days history) flagged for shade-band check ahead of Dec 16 ETD.',
    buyingHouseCause:
      'Dyeing House D (<60 days history) flagged for shade-band check ahead of Dec 16 ETD.',
    exposureUsd: 14000,
    targetRoute: '/suppliers',
    timestamp: '2 hrs ago',
  },
  {
    id: 'alt-4',
    severity: 'warning',
    poNumber: 'PO #418',
    buyerCode: 'Buyer-US-11',
    title: 'Trim Customs Buffer Tight · Cut-off in 13d',
    cause: '#5 Nylon zipper lot pending customs release; 2 days buffer remaining.',
    buyingHouseCause: '#5 Nylon zipper lot pending customs release; 2 days buffer remaining.',
    exposureUsd: 12500,
    targetRoute: '/pos',
    timestamp: '4 hrs ago',
  },
];

export const BELL_NOTIFICATIONS = CRITICAL_ALERTS.slice(0, 3);
