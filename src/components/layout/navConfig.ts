import {
  LayoutDashboard,
  ClipboardList,
  Layers,
  Factory,
  ArrowLeftRight,
  ScanText,
  MessageSquareCode,
  ShieldCheck,
  BookOpen,
  type LucideIcon,
} from 'lucide-react';
import type { UserRole, TranslationDict } from '../../i18n';

export interface NavItemConfig {
  path: string;
  key: keyof TranslationDict['nav'];
  icon: LucideIcon;
  roles: UserRole[];
  badge?: string;
}

export const NAV_ITEMS: NavItemConfig[] = [
  {
    path: '/dashboard',
    key: 'dashboard',
    icon: LayoutDashboard,
    roles: ['Merchandiser', 'Factory MD', 'Buying House'],
  },
  {
    path: '/pos',
    key: 'pos',
    icon: ClipboardList,
    roles: ['Merchandiser', 'Factory MD', 'Buying House'],
  },
  {
    path: '/bom',
    key: 'bom',
    icon: Layers,
    roles: ['Merchandiser'],
  },
  {
    path: '/suppliers',
    key: 'suppliers',
    icon: Factory,
    roles: ['Merchandiser', 'Factory MD', 'Buying House'],
  },
  {
    path: '/switch',
    key: 'switch',
    icon: ArrowLeftRight,
    roles: ['Merchandiser', 'Factory MD', 'Buying House'],
    badge: 'Hero',
  },
  {
    path: '/ocr',
    key: 'ocr',
    icon: ScanText,
    roles: ['Merchandiser'],
  },
  {
    path: '/copilot',
    key: 'copilot',
    icon: MessageSquareCode,
    roles: ['Merchandiser', 'Factory MD'],
  },
  {
    path: '/approvals',
    key: 'approvals',
    icon: ShieldCheck,
    roles: ['Merchandiser', 'Factory MD'],
  },
  {
    path: '/api-docs',
    key: 'apiDocs',
    icon: BookOpen,
    roles: ['Merchandiser', 'Factory MD', 'Buying House'],
    badge: 'Swagger',
  },
];
