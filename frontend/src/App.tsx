import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { DataModeProvider } from "./context/DataModeContext";
import { ActionsPage } from "./pages/ActionsPage";
import { ApprovalsPage } from "./pages/ApprovalsPage";
import { DriveDetailsPage } from "./pages/DriveDetailsPage";
import { DriveLogsPage } from "./pages/DriveLogsPage";
import { HistoryPage } from "./pages/HistoryPage";
import { OperationsPage } from "./pages/OperationsPage";
import { SitesPage } from "./pages/SitesPage";

export function App() {
  return (
    <DataModeProvider>
      <BrowserRouter>
        <Routes>
          <Route element={<Layout />}>
            <Route path="/" element={<OperationsPage />} />
            <Route path="/drive-logs" element={<DriveLogsPage />} />
            <Route path="/actions" element={<ActionsPage />} />
            <Route path="/approvals" element={<ApprovalsPage />} />
            <Route path="/sites" element={<SitesPage />} />
            <Route path="/history" element={<HistoryPage />} />
            <Route path="/drives" element={<DriveDetailsPage />} />
            <Route path="/drives/:driveId" element={<DriveDetailsPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </DataModeProvider>
  );
}

export default App;
