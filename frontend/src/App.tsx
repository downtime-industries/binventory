import { lazy, Suspense } from 'react'
import { Routes, Route, Navigate, Link, useLocation } from 'react-router-dom'
import MainLayout from './layouts/MainLayout'
import { useWorkspace } from './context/WorkspaceContext'
import { useRole } from './hooks/useRole'
import { useMe } from './hooks/useMe'

// Pages
import DashboardPage from './pages/DashboardPage'
import ItemsPage from './pages/ItemsPage'
import PlacesPage from './pages/PlacesPage'
import LocationPage from './pages/LocationPage'
import TagsPage from './pages/TagsPage'
import TagPage from './pages/TagPage'
import CheckedOutPage from './pages/CheckedOutPage'
import ReportPage from './pages/ReportPage'
import LabelsPage from './pages/LabelsPage'
import ScanPage from './pages/ScanPage'
import NotFoundPage from './pages/NotFoundPage'
import LoginPage from './pages/LoginPage'
import RegisterPage from './pages/RegisterPage'
import InviteAcceptPage from './pages/InviteAcceptPage'
import JoinPage from './pages/JoinPage'
import ClaimPage from './pages/ClaimPage'
import ConnectPage from './pages/ConnectPage'
import AccountPage from './pages/AccountPage'
import BillingPage from './pages/BillingPage'
import FrontDeskPage from './pages/FrontDeskPage'
import TrainingPage from './pages/TrainingPage'
import MembersPage from './pages/MembersPage'
import MCPCredentialsPage from './pages/MCPCredentialsPage'

// Only the site's operator can open this, so nobody else downloads it.
const AdminPage = lazy(() => import('./pages/AdminPage'))

// Only a tablet needs the part that reads QR codes from a camera.
const DeskPage = lazy(() => import('./pages/DeskPage'));

const AdminRoute = () => {
  const { data: me, isLoading } = useMe();
  if (isLoading) return <p role="status">loading…</p>;
  if (!me?.is_admin) return <NotFoundPage />;
  return (
    <Suspense fallback={<p role="status">loading…</p>}>
      <AdminPage />
    </Suspense>
  );
};

// Pages a borrower has no use for; the server refuses them there anyway.
const StaffRoute = ({ children }: { children: JSX.Element }) => (useRole().isBorrower ? <NotFoundPage /> : children);

// Route protection component
const ProtectedRoute = ({ children }: { children: JSX.Element }) => {
  const token = localStorage.getItem('token');
  const { workspaceId, isLoading, error } = useWorkspace();
  const { pathname } = useLocation();

  if (!token) {
    // Redirect to login if not authenticated
    return <Navigate to="/login" replace />;
  }

  if (isLoading) {
    return <div className="flex h-screen items-center justify-center" role="status">loading…</div>;
  }

  if (error || !workspaceId) {
    // Someone with no workspace left can still delete their account.
    if (pathname === '/account') {
      return (
        <main className="mx-auto w-full max-w-3xl px-4 py-8">
          <AccountPage />
        </main>
      );
    }
    return (
      <div className="flex h-screen items-center justify-center text-center px-4">
        <div>
          <p className="text-title font-medium">
            {error || 'No workspace is available for this account.'}
          </p>
          <p className="mt-2 text-sm text-muted">
            Try refreshing, or contact support if this keeps happening.
          </p>
          <Link to="/account" className="link mt-6 inline-block text-sm">
            your account
          </Link>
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
      <Route path="/join/:token" element={<JoinPage />} />
      <Route path="/claim/:token" element={<ClaimPage />} />
      <Route path="/p/:id" element={<ScanPage kind="place" />} />
      <Route path="/i/:id" element={<ScanPage kind="item" />} />
      <Route path="/desk" element={<Suspense fallback={null}><DeskPage /></Suspense>} />
      <Route path="/connect" element={<ConnectPage />} />
      <Route path="/billing" element={<BillingPage />} />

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
        <Route path="labels" element={<StaffRoute><LabelsPage /></StaffRoute>} />
        <Route path="report" element={<StaffRoute><ReportPage /></StaffRoute>} />
        <Route path="members" element={<StaffRoute><MembersPage /></StaffRoute>} />
        <Route path="front-desk" element={<StaffRoute><FrontDeskPage /></StaffRoute>} />
        <Route path="training" element={<StaffRoute><TrainingPage /></StaffRoute>} />
        <Route path="mcp-access" element={<MCPCredentialsPage />} />
        <Route path="account" element={<AccountPage />} />
        <Route path="admin" element={<AdminRoute />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  )
}

export default App
