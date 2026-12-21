import React, { Suspense } from 'react';
import { HashRouter, Routes, Route, Navigate } from 'react-router-dom';
import { AppProvider } from './context/AppContext';
import { AppShell } from './components/layout/AppShell';
import { RequireRole } from './components/auth/RequireRole';
import { AppErrorBoundary } from './components/AppErrorBoundary';

const DashboardPage = React.lazy(() =>
  import('./pages/DashboardPage').then((m) => ({ default: m.DashboardPage }))
);
const PosPage = React.lazy(() => import('./pages/PosPage').then((m) => ({ default: m.PosPage })));
const BomPage = React.lazy(() => import('./pages/BomPage').then((m) => ({ default: m.BomPage })));
const SuppliersPage = React.lazy(() =>
  import('./pages/SuppliersPage').then((m) => ({ default: m.SuppliersPage }))
);
const SwitchPage = React.lazy(() =>
  import('./pages/SwitchPage').then((m) => ({ default: m.SwitchPage }))
);
const OcrPage = React.lazy(() => import('./pages/OcrPage').then((m) => ({ default: m.OcrPage })));
const CopilotPage = React.lazy(() =>
  import('./pages/CopilotPage').then((m) => ({ default: m.CopilotPage }))
);
const ApprovalsPage = React.lazy(() =>
  import('./pages/ApprovalsPage').then((m) => ({ default: m.ApprovalsPage }))
);
const ApiDocsPage = React.lazy(() =>
  import('./pages/ApiDocsPage').then((m) => ({ default: m.ApiDocsPage }))
);

const PageFallback: React.FC = () => (
  <div className="space-y-4 animate-pulse" aria-busy="true" aria-label="Loading view">
    <div className="h-24 rounded-xl bg-slate-200" />
    <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
      <div className="h-36 rounded-xl bg-slate-200" />
      <div className="h-36 rounded-xl bg-slate-200" />
      <div className="h-36 rounded-xl bg-slate-200" />
    </div>
  </div>
);

export function App() {
  return (
    <AppErrorBoundary>
      <AppProvider>
        <HashRouter>
          <AppShell>
            <Suspense fallback={<PageFallback />}>
              <Routes>
                <Route path="/" element={<Navigate to="/dashboard" replace />} />
                <Route path="/overview" element={<Navigate to="/dashboard" replace />} />
                <Route
                  path="/dashboard"
                  element={
                    <RequireRole allowed={['Merchandiser', 'Factory MD', 'Buying House']}>
                      <DashboardPage />
                    </RequireRole>
                  }
                />
                <Route
                  path="/pos"
                  element={
                    <RequireRole allowed={['Merchandiser', 'Factory MD', 'Buying House']}>
                      <PosPage />
                    </RequireRole>
                  }
                />
                <Route
                  path="/bom"
                  element={
                    <RequireRole allowed={['Merchandiser']}>
                      <BomPage />
                    </RequireRole>
                  }
                />
                <Route
                  path="/suppliers"
                  element={
                    <RequireRole allowed={['Merchandiser', 'Factory MD', 'Buying House']}>
                      <SuppliersPage />
                    </RequireRole>
                  }
                />
                <Route
                  path="/switch"
                  element={
                    <RequireRole allowed={['Merchandiser', 'Factory MD', 'Buying House']}>
                      <SwitchPage />
                    </RequireRole>
                  }
                />
                <Route
                  path="/ocr"
                  element={
                    <RequireRole allowed={['Merchandiser']}>
                      <OcrPage />
                    </RequireRole>
                  }
                />
                <Route
                  path="/copilot"
                  element={
                    <RequireRole allowed={['Merchandiser', 'Factory MD']}>
                      <CopilotPage />
                    </RequireRole>
                  }
                />
                <Route
                  path="/approvals"
                  element={
                    <RequireRole allowed={['Merchandiser', 'Factory MD']}>
                      <ApprovalsPage />
                    </RequireRole>
                  }
                />
                <Route
                  path="/api-docs"
                  element={
                    <RequireRole allowed={['Merchandiser', 'Factory MD', 'Buying House']}>
                      <ApiDocsPage />
                    </RequireRole>
                  }
                />
                <Route path="*" element={<Navigate to="/dashboard" replace />} />
              </Routes>
            </Suspense>
          </AppShell>
        </HashRouter>
      </AppProvider>
    </AppErrorBoundary>
  );
}

export default App;
