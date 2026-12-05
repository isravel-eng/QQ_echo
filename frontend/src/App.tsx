import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router';
import { Layout } from './components/Layout';
import { CardSkeleton } from './components/LoadingSkeleton';
import { AuthProvider, useAuth } from './contexts/AuthContext';
import { AskMemoryPage } from './pages/AskMemoryPage';
import { DashboardPage } from './pages/DashboardPage';
import { DecisionDetailPage } from './pages/DecisionDetailPage';
import { DiscoveryDetailPage } from './pages/DiscoveryDetailPage';
import { DiscoveryFeedPage } from './pages/DiscoveryFeedPage';
import { DocumentsPage } from './pages/DocumentsPage';
import { EvidenceViewerPage } from './pages/EvidenceViewerPage';
import { LoginPage } from './pages/LoginPage';
import { SettingsPage } from './pages/SettingsPage';
import { SourcesPage } from './pages/SourcesPage';
import { TimelinePage } from './pages/TimelinePage';

function RequireAuth({ children }: { children: ReactNode }) {
  const { isAuthenticated, isLoading } = useAuth();
  const location = useLocation();

  if (isLoading) {
    return (
      <div className="min-h-screen bg-canvas p-8 max-w-4xl mx-auto">
        <CardSkeleton count={2} />
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  return <>{children}</>;
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        element={
          <RequireAuth>
            <Layout />
          </RequireAuth>
        }
      >
        <Route index element={<DashboardPage />} />
        <Route path="ask" element={<AskMemoryPage />} />
        <Route path="discoveries" element={<DiscoveryFeedPage />} />
        <Route path="discoveries/:discoveryId" element={<DiscoveryDetailPage />} />
        <Route path="timeline" element={<TimelinePage />} />
        <Route path="decisions/:decisionId" element={<DecisionDetailPage />} />
        <Route path="evidence/:knowledgeId" element={<EvidenceViewerPage />} />
        <Route path="documents" element={<DocumentsPage />} />
        <Route path="sources" element={<SourcesPage />} />
        <Route path="settings" element={<SettingsPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

const defaultQueryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      retry: false,
      refetchOnWindowFocus: false,
    },
  },
});

export function App() {
  return (
    <QueryClientProvider client={defaultQueryClient}>
      <AuthProvider>
        <BrowserRouter>
          <AppRoutes />
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}

export default App;
