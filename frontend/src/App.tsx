import { Routes, Route, Navigate } from 'react-router-dom'
import { useState, useEffect } from 'react'
import MainLayout from './layouts/MainLayout'
import { useWorkspace } from './context/WorkspaceContext'

// Pages
import HomePage from './pages/HomePage'
import TagPage from './pages/TagPage'
import AreaPage from './pages/AreaPage'
import ContainerPage from './pages/ContainerPage'
import BinPage from './pages/BinPage'
import CheckedOutPage from './pages/CheckedOutPage'
import NotFoundPage from './pages/NotFoundPage'
import LoginPage from './pages/LoginPage'
import RegisterPage from './pages/RegisterPage'
import InviteAcceptPage from './pages/InviteAcceptPage'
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
    return <div className="flex h-screen items-center justify-center">Loading...</div>;
  }

  if (error || !workspaceId) {
    return (
      <div className="flex h-screen items-center justify-center text-center px-4">
        <div>
          <p className="text-lg font-medium text-gray-900 dark:text-white">
            {error || 'No workspace is available for this account.'}
          </p>
          <p className="mt-2 text-sm text-gray-500 dark:text-gray-400">
            Try refreshing, or contact support if this keeps happening.
          </p>
        </div>
      </div>
    );
  }

  return children;
};

function App() {
  const [isInitializing, setIsInitializing] = useState(true);
  
  useEffect(() => {
    // Check if there's a token on app load
    const token = localStorage.getItem('token');
    
    // Add a small delay to prevent flashing of login page
    setTimeout(() => {
      setIsInitializing(false);
    }, 300);
  }, []);
  
  if (isInitializing) {
    return <div className="flex h-screen items-center justify-center">Loading...</div>;
  }
  
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />
      <Route path="/invite/:token" element={<InviteAcceptPage />} />

      <Route path="/" element={
        <ProtectedRoute>
          <MainLayout />
        </ProtectedRoute>
      }>
        <Route index element={<HomePage />} />
        <Route path="tags/:tag" element={<TagPage />} />
        <Route path="areas/:id" element={<AreaPage />} />
        <Route path="containers/:id" element={<ContainerPage />} />
        <Route path="bins/:id" element={<BinPage />} />
        <Route path="checked-out" element={<CheckedOutPage />} />
        <Route path="members" element={<MembersPage />} />
        <Route path="mcp-access" element={<MCPCredentialsPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  )
}

export default App
