import { HashRouter, Routes, Route, Navigate } from 'react-router-dom';
import { AppProvider } from './context/AppContext';
import { AppShell } from './components/layout/AppShell';
import { DashboardPage } from './pages/DashboardPage';
import { PosPage } from './pages/PosPage';
import { BomPage } from './pages/BomPage';
import { SuppliersPage } from './pages/SuppliersPage';
import { SwitchPage } from './pages/SwitchPage';
import { OcrPage } from './pages/OcrPage';
import { CopilotPage } from './pages/CopilotPage';
import { ApprovalsPage } from './pages/ApprovalsPage';

export function App() {
  return (
    <AppProvider>
      <HashRouter>
        <AppShell>
          <Routes>
            <Route path="/" element={<Navigate to="/dashboard" replace />} />
            <Route path="/overview" element={<Navigate to="/dashboard" replace />} />
            <Route path="/dashboard" element={<DashboardPage />} />
            <Route path="/pos" element={<PosPage />} />
            <Route path="/bom" element={<BomPage />} />
            <Route path="/suppliers" element={<SuppliersPage />} />
            <Route path="/switch" element={<SwitchPage />} />
            <Route path="/ocr" element={<OcrPage />} />
            <Route path="/copilot" element={<CopilotPage />} />
            <Route path="/approvals" element={<ApprovalsPage />} />
            <Route path="*" element={<Navigate to="/dashboard" replace />} />
          </Routes>
        </AppShell>
      </HashRouter>
    </AppProvider>
  );
}

export default App;
