import React, { useState, useRef, useEffect } from 'react';
import { NavLink, useNavigate, useLocation } from 'react-router-dom';
import {
  Bell,
  ChevronLeft,
  ChevronRight,
  Building2,
  Menu,
  RotateCcw,
  Search,
  ShieldAlert,
  Sparkles,
  UserCheck,
  X,
  Globe,
} from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';
import { useApp } from '../../context/AppContext';
import { NAV_ITEMS } from './navConfig';
import { CRITICAL_ALERTS } from '../../data/alerts';
import { Badge, RiskChip, Toast } from '../ui';
import type { UserRole } from '../../i18n';
import { resetDemo } from '../../api/client';

const ROLES: UserRole[] = ['Merchandiser', 'Factory MD', 'Buying House'];

export const AppShell: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { state, dispatch, t, isBuyingHouse, pushToast, refreshLive } = useApp();
  const navigate = useNavigate();
  const location = useLocation();
  const [bellOpen, setBellOpen] = useState(false);
  const [searchText, setSearchText] = useState('');
  const bellRef = useRef<HTMLDivElement>(null);

  const visibleAlerts = CRITICAL_ALERTS.filter((a) =>
    isBuyingHouse ? a.buyerCode === state.buyerScope : true
  ).slice(0, 3);

  useEffect(() => {
    let active = true;
    void refreshLive().then((ok) => {
      if (!active) return;
      if (!ok) dispatch({ type: 'SET_API_MODE', payload: 'offline' });
    });
    return () => {
      active = false;
    };
  }, [dispatch, refreshLive, state.role]);

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (bellRef.current && !bellRef.current.contains(e.target as Node)) {
        setBellOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setBellOpen(false);
    };
    document.addEventListener('mousedown', onDocClick);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDocClick);
      document.removeEventListener('keydown', onKey);
    };
  }, []);

  // Close mobile drawer on route change
  useEffect(() => {
    dispatch({ type: 'SET_MOBILE_DRAWER', payload: false });
  }, [location.pathname, dispatch]);

  const visibleNavItems = NAV_ITEMS.filter((item) => item.roles.includes(state.role));

  const currentNav = NAV_ITEMS.find((item) => item.path === location.pathname);
  const pageTitle = currentNav ? t.pageTitles[currentNav.key] : t.appName;

  const renderSidebarBody = (isMobile: boolean) => {
    const collapsed = !isMobile && state.sidebarCollapsed;
    return (
      <div className="flex flex-col h-full bg-[#0B1530] text-slate-100 select-none">
        {/* Brand Header */}
        <div className="h-16 px-4 flex items-center justify-between border-b border-white/10 shrink-0">
          <button
            type="button"
            onClick={() => navigate('/dashboard')}
            className="flex items-center gap-2.5 text-left min-w-0"
          >
            <div className="w-8 h-8 rounded-lg bg-teal-500 flex items-center justify-center text-[#0B1530] font-bold shrink-0">
              <Sparkles className="w-4 h-4" aria-hidden="true" />
            </div>
            {!collapsed && (
              <div className="min-w-0">
                <div className="text-sm font-bold text-white leading-tight truncate">
                  SupplyChain Guardian
                </div>
                <div className="text-[11px] text-teal-300 font-medium">RMG Control Tower</div>
              </div>
            )}
          </button>
          {isMobile ? (
            <button
              type="button"
              onClick={() => dispatch({ type: 'SET_MOBILE_DRAWER', payload: false })}
              aria-label="Close navigation menu"
              className="p-1.5 rounded-lg text-slate-300 hover:bg-white/10"
            >
              <X className="w-5 h-5" />
            </button>
          ) : (
            <button
              type="button"
              onClick={() => dispatch({ type: 'TOGGLE_SIDEBAR' })}
              aria-label={t.buttons.collapse}
              className="p-1.5 rounded-lg text-slate-300 hover:bg-white/10 hidden md:inline-flex"
            >
              {collapsed ? (
                <ChevronRight className="w-4 h-4" />
              ) : (
                <ChevronLeft className="w-4 h-4" />
              )}
            </button>
          )}
        </div>

        {/* Nav Links */}
        <nav aria-label="Main navigation" className="flex-1 overflow-y-auto px-2.5 py-4 space-y-1">
          {visibleNavItems.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.path}
                to={item.path}
                end={item.path === '/'}
                className={({ isActive }) =>
                  `flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors ${
                    isActive
                      ? 'bg-teal-500/20 text-teal-300 border border-teal-400/30'
                      : 'text-slate-300 hover:bg-white/10 hover:text-white border border-transparent'
                  }`
                }
              >
                <Icon className="w-4 h-4 shrink-0" aria-hidden="true" />
                {!collapsed && (
                  <>
                    <span className="truncate flex-1">{t.nav[item.key]}</span>
                    {item.badge && (
                      <span className="text-[10px] font-bold uppercase px-1.5 py-0.5 rounded bg-teal-500 text-[#0B1530]">
                        {item.badge}
                      </span>
                    )}
                  </>
                )}
              </NavLink>
            );
          })}
        </nav>

        {/* Role Switcher at bottom */}
        <div className="p-3 border-t border-white/10 bg-[#081024] shrink-0">
          {!collapsed ? (
            <div className="space-y-2">
              <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                <UserCheck className="w-3.5 h-3.5 text-teal-400" aria-hidden="true" />
                <span>{t.roleLabel}</span>
              </div>
              <div className="grid grid-cols-1 gap-1" role="radiogroup" aria-label={t.roleLabel}>
                {ROLES.map((role) => {
                  const active = state.role === role;
                  return (
                    <button
                      key={role}
                      type="button"
                      role="radio"
                      aria-checked={active}
                      onClick={() => dispatch({ type: 'SET_ROLE', payload: role })}
                      className={`w-full text-left px-2.5 py-1.5 rounded-md text-xs font-medium transition-colors flex items-center justify-between ${
                        active
                          ? 'bg-teal-500 text-[#0B1530] font-semibold'
                          : 'bg-white/5 text-slate-300 hover:bg-white/10'
                      }`}
                    >
                      <span>{t.roles[role]}</span>
                      {role === 'Buying House' && (
                        <span className="text-[10px] opacity-80">Privacy</span>
                      )}
                    </button>
                  );
                })}
              </div>
            </div>
          ) : (
            <button
              type="button"
              onClick={() => {
                const idx = ROLES.indexOf(state.role);
                const next = ROLES[(idx + 1) % ROLES.length];
                dispatch({ type: 'SET_ROLE', payload: next });
              }}
              title={`${t.roleLabel}: ${t.roles[state.role]}`}
              aria-label={`${t.roleLabel}: ${t.roles[state.role]}`}
              className="w-full p-2 rounded-lg bg-white/10 hover:bg-white/15 flex items-center justify-center text-teal-300"
            >
              <UserCheck className="w-4 h-4" />
            </button>
          )}
        </div>
      </div>
    );
  };

  return (
    <div className="min-h-screen flex bg-[#F5F7FB] text-slate-900">
      {/* Desktop Sidebar */}
      <aside
        className={`hidden md:block shrink-0 transition-all duration-200 ${
          state.sidebarCollapsed ? 'w-[72px]' : 'w-64'
        }`}
      >
        <div className="sticky top-0 h-screen">{renderSidebarBody(false)}</div>
      </aside>

      {/* Mobile Drawer Sidebar */}
      <AnimatePresence>
        {state.mobileDrawerOpen && (
          <div className="fixed inset-0 z-50 md:hidden flex">
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              onClick={() => dispatch({ type: 'SET_MOBILE_DRAWER', payload: false })}
              className="fixed inset-0 bg-slate-900/60"
            />
            <motion.aside
              initial={{ x: -280 }}
              animate={{ x: 0 }}
              exit={{ x: -280 }}
              transition={{ duration: 0.2 }}
              className="relative w-72 max-w-[85vw] h-full z-10 shadow-2xl"
            >
              {renderSidebarBody(true)}
            </motion.aside>
          </div>
        )}
      </AnimatePresence>

      {/* Main Content Column */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Top Bar */}
        <header className="sticky top-0 z-30 bg-white/95 backdrop-blur border-b border-slate-200">
          <div className="px-3 sm:px-6 min-h-16 py-2 flex flex-wrap items-center justify-between gap-2">
            {/* Left cluster */}
            <div className="flex items-center gap-2.5 min-w-0">
              <button
                type="button"
                onClick={() => dispatch({ type: 'SET_MOBILE_DRAWER', payload: true })}
                aria-label="Open navigation menu"
                className="md:hidden p-2 rounded-lg border border-slate-200 text-slate-700 hover:bg-slate-100"
              >
                <Menu className="w-5 h-5" />
              </button>

              <div className="min-w-0">
                <h1 className="text-sm sm:text-base font-bold text-slate-900 truncate">
                  {pageTitle}
                </h1>
                <div className="flex items-center gap-1.5 text-xs text-slate-500">
                  <Building2 className="w-3.5 h-3.5 text-teal-600 shrink-0" aria-hidden="true" />
                  <span className="truncate">{t.factoryLabel}</span>
                </div>
              </div>
            </div>

            {/* Right cluster */}
            <div className="flex items-center gap-2 flex-wrap">
              {/* Live PO / Buyer / Mill Search */}
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const q = searchText.trim();
                  navigate(q ? `/pos?q=${encodeURIComponent(q)}` : '/pos');
                }}
                className="relative hidden lg:block"
              >
                <Search
                  className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2"
                  aria-hidden="true"
                />
                <input
                  type="search"
                  value={searchText}
                  onChange={(e) => setSearchText(e.target.value)}
                  aria-label={t.searchPlaceholder}
                  placeholder={t.searchPlaceholder}
                  className="pl-9 pr-3 py-1.5 text-xs rounded-lg border border-slate-200 bg-slate-50 text-slate-800 w-56 focus:bg-white focus:outline-none focus:ring-2 focus:ring-teal-500"
                />
              </form>

              {/* Reset Demo State */}
              <button
                type="button"
                onClick={() => {
                  void (async () => {
                    if (state.apiMode === 'live') {
                      const reset = await resetDemo();
                      if (!reset.ok) {
                        pushToast({
                          variant: 'error',
                          title: 'Demo reset failed',
                          description: 'The API did not reset the demo database.',
                        });
                        return;
                      }
                      await refreshLive();
                    }
                    dispatch({ type: 'RESET_DEMO' });
                    if (state.apiMode === 'live') await refreshLive();
                    pushToast({
                      variant: 'info',
                      title: 'Demo state reset',
                      description: 'PO #409 deficit, simulator inputs, and approval drafts restored.',
                    });
                  })();
                }}
                aria-label="Reset demo data"
                title="Reset demo state"
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-xs font-semibold text-slate-700"
              >
                <RotateCcw className="w-3.5 h-3.5 text-slate-600" aria-hidden="true" />
                <span className="hidden sm:inline">Reset</span>
              </button>

              {/* Live API / Offline Replay badge */}
              <Badge
                variant={state.apiMode === 'live' ? 'teal' : 'amber'}
                icon={<ShieldAlert className="w-3.5 h-3.5" aria-hidden="true" />}
              >
                {state.apiMode === 'live' ? 'Live FastAPI Connected' : t.simBadge}
              </Badge>

              {/* Language Toggle */}
              <button
                type="button"
                onClick={() => dispatch({ type: 'TOGGLE_LANGUAGE' })}
                aria-label="Toggle language EN / বাংলা"
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-xs font-semibold text-slate-700"
              >
                <Globe className="w-3.5 h-3.5 text-teal-600" aria-hidden="true" />
                <span>{state.language === 'en' ? 'EN / বাং' : 'বাং / EN'}</span>
              </button>

              {/* Notifications Bell */}
              <div className="relative" ref={bellRef}>
                <button
                  type="button"
                  onClick={() => setBellOpen((o) => !o)}
                  aria-label={`${t.notificationsTitle} (${visibleAlerts.length})`}
                  aria-expanded={bellOpen}
                  className="relative p-2 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-slate-700"
                >
                  <Bell className="w-4 h-4" />
                  <span className="absolute -top-1 -right-1 w-4 h-4 rounded-full bg-red-500 text-white text-[10px] font-bold flex items-center justify-center">
                    {visibleAlerts.length}
                  </span>
                </button>

                {bellOpen && (
                  <div className="absolute right-0 mt-2 w-80 max-w-[90vw] bg-white rounded-xl border border-slate-200 shadow-xl z-50 overflow-hidden">
                    <div className="px-4 py-2.5 bg-slate-50 border-b border-slate-200 flex items-center justify-between">
                      <span className="text-xs font-bold uppercase tracking-wide text-slate-700">
                        {t.notificationsTitle} ({visibleAlerts.length})
                      </span>
                      <span className="text-[11px] text-slate-500">
                        {isBuyingHouse ? state.buyerScope : t.simBadge}
                      </span>
                    </div>
                    <div className="divide-y divide-slate-100">
                      {visibleAlerts.map((item) => {
                        const safeTarget =
                          isBuyingHouse && (item.targetRoute === '/bom' || item.targetRoute === '/approvals')
                            ? '/pos'
                            : item.targetRoute;
                        return (
                          <button
                            key={item.id}
                            type="button"
                            onClick={() => {
                              setBellOpen(false);
                              navigate(safeTarget);
                            }}
                            className="w-full text-left px-4 py-3 hover:bg-slate-50 transition-colors space-y-1"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="text-xs font-bold text-slate-900">
                                {item.poNumber} · {item.buyerCode}
                              </span>
                              <RiskChip level={item.severity} />
                            </div>
                            <p className="text-xs text-slate-700 font-medium">{item.title}</p>
                            <p className="text-[11px] text-slate-500">{item.timestamp}</p>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                )}
              </div>

              {/* Avatar / Role Pill */}
              <div
                className="flex items-center gap-2 pl-2 border-l border-slate-200"
                title={`${t.roleLabel}: ${t.roles[state.role]}`}
              >
                <div className="w-8 h-8 rounded-full bg-[#0B1530] text-teal-300 text-xs font-bold flex items-center justify-center shrink-0">
                  {state.role === 'Merchandiser'
                    ? 'MR'
                    : state.role === 'Factory MD'
                    ? 'MD'
                    : 'BH'}
                </div>
                <span className="hidden xl:inline text-xs font-semibold text-slate-700">
                  {t.roles[state.role]}
                </span>
              </div>
            </div>
          </div>
        </header>

        {/* Main View */}
        <main className="flex-1 p-4 sm:p-6 max-w-[1440px] w-full mx-auto">
          <motion.div
            key={location.pathname}
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.16 }}
          >
            {children}
          </motion.div>
        </main>

        {/* Required Footer */}
        <footer className="border-t border-slate-200 bg-white px-4 sm:px-6 py-3 text-xs text-slate-500 flex flex-col sm:flex-row items-center justify-between gap-2">
          <span>{t.footerDisclaimer}</span>
          <span>Aethermind 2026 (BUCC) · Track 2.5 Round 1 Prototype</span>
        </footer>
      </div>

      {/* Global Toasts */}
      <Toast
        toasts={state.toasts}
        onDismiss={(id) => dispatch({ type: 'DISMISS_TOAST', payload: id })}
      />
    </div>
  );
};
