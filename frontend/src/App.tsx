import { Routes, Route, Navigate } from 'react-router-dom'
import MainLayout from './layouts/MainLayout'
import { useWorkspace } from './context/WorkspaceContext'

// Pages
import DashboardPage from './pages/DashboardPage'
import ItemsPage from './pages/ItemsPage'
import PlacesPage from './pages/PlacesPage'
import LocationPage from './pages/LocationPage'
import TagsPage from './pages/TagsPage'
import TagPage from './pages/TagPage'
import CheckedOutPage from './pages/CheckedOutPage'
import NotFoundPage from './pages/NotFoundPage'
import LoginPage from './pages/LoginPage'
import RegisterPage from './pages/RegisterPage'
import InviteAcceptPage from './pages/InviteAcceptPage'
import ClaimPage from './pages/ClaimPage'
import MembersPage from './pages/MembersPage'
import MCPCredentialsPage from './pages/MCPCredentialsPage'

// Route protection component
const ProtectedRoute = ({ children }: { children: JSX.Element }) => {
  const token = localStorage.getItem('token');
  const { workspaceId, isLoading, error } = useWorkspace();

  if (!token) {
    // Redirect to login if not authenticated
    return <Navigate to="/login" replace />;
  }

  if (isLoading) {
    return <div className="flex h-screen items-center justify-center" role="status">loading…</div>;
  }

  if (error || !workspaceId) {
    return (
      <div className="flex h-screen items-center justify-center text-center px-4">
        <div>
          <p className="text-title font-medium">
            {error || 'No workspace is available for this account.'}
          </p>
          <p className="mt-2 text-sm text-muted">
            Try refreshing, or contact support if this keeps happening.
          </p>
        </div>
      </div>
    );
  }

  return children;
};

function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />
      <Route path="/invite/:token" element={<InviteAcceptPage />} />
      <Route path="/claim/:token" element={<ClaimPage />} />

      <Route path="/" element={
        <ProtectedRoute>
          <MainLayout />
        </ProtectedRoute>
      }>
        <Route index element={<DashboardPage />} />
        <Route path="items" element={<ItemsPage />} />
        <Route path="locations" element={<PlacesPage />} />
        <Route path="tags" element={<TagsPage />} />
        <Route path="tags/:tag" element={<TagPage />} />
        <Route path="areas/:id" element={<LocationPage />} />
        <Route path="containers/:id" element={<LocationPage />} />
        <Route path="bins/:id" element={<LocationPage />} />
        <Route path="checked-out" element={<CheckedOutPage />} />
        <Route path="members" element={<MembersPage />} />
        <Route path="mcp-access" element={<MCPCredentialsPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  )
}

export default App
