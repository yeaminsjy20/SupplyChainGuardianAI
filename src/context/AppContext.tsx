import React, { createContext, useContext, useReducer, useCallback } from 'react';
import { i18n, type Language, type UserRole, type TranslationDict } from '../i18n';
import {
  INITIAL_APPROVAL_DRAFTS,
  INITIAL_AUDIT_LOG,
  type ApprovalDraft,
  type ApprovalStatus,
  type AuditLogEntry,
} from '../data/approvals';

export interface SwitchInputs {
  deficitKg: number;
  airFreightUsd: number;
  millPremiumUsd: number;
  udFeeUsd: number;
  udDays: number;
  daysToCutoff: number;
  moqKg: number;
  partialAirFreight: boolean;
  tonnes: number;
  km: number;
}

export interface LedgerEntry {
  id: string;
  challanNo: string;
  supplier: string;
  poRef: string;
  material: string;
  qty: number;
  unit: string;
  totalUsd: number;
  verifiedAt: string;
}

export interface ToastMessage {
  id: string;
  title: string;
  description?: string;
  variant: 'success' | 'warning' | 'error' | 'info';
}

interface AppState {
  language: Language;
  role: UserRole;
  sidebarCollapsed: boolean;
  mobileDrawerOpen: boolean;
  recommendedBannerDismissed: boolean;
  switchInputs: SwitchInputs;
  approvals: ApprovalDraft[];
  auditLog: AuditLogEntry[];
  ledgerRows: LedgerEntry[];
  toasts: ToastMessage[];
}

export const DEFAULT_SWITCH_INPUTS: SwitchInputs = {
  deficitKg: 1400,
  airFreightUsd: 28000,
  millPremiumUsd: 1850,
  udFeeUsd: 350,
  udDays: 2,
  daysToCutoff: 9,
  moqKg: 1500,
  partialAirFreight: false,
  tonnes: 2.5,
  km: 7500,
};

const initialState: AppState = {
  language: 'en',
  role: 'Merchandiser',
  sidebarCollapsed: false,
  mobileDrawerOpen: false,
  recommendedBannerDismissed: false,
  switchInputs: DEFAULT_SWITCH_INPUTS,
  approvals: INITIAL_APPROVAL_DRAFTS,
  auditLog: INITIAL_AUDIT_LOG,
  ledgerRows: [],
  toasts: [],
};

type Action =
  | { type: 'SET_LANGUAGE'; payload: Language }
  | { type: 'TOGGLE_LANGUAGE' }
  | { type: 'SET_ROLE'; payload: UserRole }
  | { type: 'TOGGLE_SIDEBAR' }
  | { type: 'SET_MOBILE_DRAWER'; payload: boolean }
  | { type: 'DISMISS_RECOMMENDED_BANNER' }
  | { type: 'UPDATE_SWITCH_INPUTS'; payload: Partial<SwitchInputs> }
  | { type: 'RESET_SWITCH_INPUTS' }
  | {
      type: 'UPDATE_APPROVAL_DRAFT';
      payload: { id: string; subject?: string; body?: string; status?: ApprovalStatus };
    }
  | { type: 'ADD_AUDIT_LOG'; payload: Omit<AuditLogEntry, 'id' | 'timestamp'> }
  | { type: 'ADD_LEDGER_ROW'; payload: Omit<LedgerEntry, 'id' | 'verifiedAt'> }
  | { type: 'ADD_TOAST'; payload: ToastMessage }
  | { type: 'DISMISS_TOAST'; payload: string };

function nowStamp(): string {
  const d = new Date();
  const hh = String(d.getHours()).padStart(2, '0');
  const mm = String(d.getMinutes()).padStart(2, '0');
  return `2026-12-04 ${hh}:${mm}`;
}

function appReducer(state: AppState, action: Action): AppState {
  switch (action.type) {
    case 'SET_LANGUAGE':
      return { ...state, language: action.payload };
    case 'TOGGLE_LANGUAGE':
      return { ...state, language: state.language === 'en' ? 'bn' : 'en' };
    case 'SET_ROLE':
      return { ...state, role: action.payload };
    case 'TOGGLE_SIDEBAR':
      return { ...state, sidebarCollapsed: !state.sidebarCollapsed };
    case 'SET_MOBILE_DRAWER':
      return { ...state, mobileDrawerOpen: action.payload };
    case 'DISMISS_RECOMMENDED_BANNER':
      return { ...state, recommendedBannerDismissed: true };
    case 'UPDATE_SWITCH_INPUTS':
      return {
        ...state,
        switchInputs: { ...state.switchInputs, ...action.payload },
      };
    case 'RESET_SWITCH_INPUTS':
      return { ...state, switchInputs: DEFAULT_SWITCH_INPUTS };
    case 'UPDATE_APPROVAL_DRAFT':
      return {
        ...state,
        approvals: state.approvals.map((draft) =>
          draft.id === action.payload.id
            ? {
                ...draft,
                ...(action.payload.subject !== undefined ? { subject: action.payload.subject } : {}),
                ...(action.payload.body !== undefined ? { body: action.payload.body } : {}),
                ...(action.payload.status !== undefined ? { status: action.payload.status } : {}),
              }
            : draft
        ),
      };
    case 'ADD_AUDIT_LOG':
      return {
        ...state,
        auditLog: [
          {
            id: `log-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
            timestamp: nowStamp(),
            ...action.payload,
          },
          ...state.auditLog,
        ],
      };
    case 'ADD_LEDGER_ROW':
      return {
        ...state,
        ledgerRows: [
          {
            id: `led-${Date.now()}`,
            verifiedAt: nowStamp(),
            ...action.payload,
          },
          ...state.ledgerRows,
        ],
      };
    case 'ADD_TOAST':
      return {
        ...state,
        toasts: [...state.toasts.slice(-3), action.payload],
      };
    case 'DISMISS_TOAST':
      return {
        ...state,
        toasts: state.toasts.filter((t) => t.id !== action.payload),
      };
    default:
      return state;
  }
}

interface AppContextValue {
  state: AppState;
  dispatch: React.Dispatch<Action>;
  t: TranslationDict;
  isBuyingHouse: boolean;
  pushToast: (toast: Omit<ToastMessage, 'id'>) => void;
}

const AppContext = createContext<AppContextValue | null>(null);

export const AppProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [state, dispatch] = useReducer(appReducer, initialState);

  const pushToast = useCallback((toast: Omit<ToastMessage, 'id'>) => {
    const id = `toast-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    dispatch({ type: 'ADD_TOAST', payload: { ...toast, id } });
    window.setTimeout(() => {
      dispatch({ type: 'DISMISS_TOAST', payload: id });
    }, 4200);
  }, []);

  const t = i18n[state.language];
  const isBuyingHouse = state.role === 'Buying House';

  return (
    <AppContext.Provider value={{ state, dispatch, t, isBuyingHouse, pushToast }}>
      {children}
    </AppContext.Provider>
  );
};

export function useApp(): AppContextValue {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error('useApp must be used inside AppProvider');
  return ctx;
}
