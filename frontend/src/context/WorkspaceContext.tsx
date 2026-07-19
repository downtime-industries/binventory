import React, { createContext, useState, useEffect, useContext, ReactNode } from 'react';
import { workspacesAPI } from '../api/api';
import type { Membership } from '../types';

interface WorkspaceContextType {
  workspaceId: number | null;
  memberships: Membership[];
  isLoading: boolean;
  error: string | null;
  switchWorkspace: (workspaceId: number) => void;
}

const WorkspaceContext = createContext<WorkspaceContextType | undefined>(undefined);

interface WorkspaceProviderProps {
  children: ReactNode;
}

export const WorkspaceProvider: React.FC<WorkspaceProviderProps> = ({ children }) => {
  const [workspaceId, setWorkspaceId] = useState<number | null>(() => {
    const stored = localStorage.getItem('workspaceId');
    return stored ? Number(stored) : null;
  });
  const [memberships, setMemberships] = useState<Membership[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    if (!localStorage.getItem('token')) {
      setIsLoading(false);
      return;
    }

    workspacesAPI
      .listMyWorkspaces()
      .then((fetched) => {
        if (cancelled) return;
        setMemberships(fetched);

        if (fetched.length === 0) {
          setError('No workspace is available for this account yet.');
          setWorkspaceId(null);
          localStorage.removeItem('workspaceId');
          return;
        }

        // Keep whatever was already selected if it's still one of this
        // account's memberships (e.g. after a page reload); otherwise
        // default to the first.
        const stored = localStorage.getItem('workspaceId');
        const storedId = stored ? Number(stored) : null;
        const stillValid = storedId !== null && fetched.some((m) => m.workspace.id === storedId);

        const id = stillValid ? (storedId as number) : fetched[0].workspace.id;
        setWorkspaceId(id);
        localStorage.setItem('workspaceId', String(id));
      })
      .catch(() => {
        if (!cancelled) setError('Failed to load your workspace.');
      })
      .finally(() => {
        if (!cancelled) setIsLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, []);

  const switchWorkspace = (id: number) => {
    workspacesAPI.switchTo(id);
    // A full reload is deliberate: react-query's cache keys don't include
    // the workspace, so switching in-place would show stale data from the
    // previous workspace until every query happened to refetch.
    window.location.href = '/';
  };

  return (
    <WorkspaceContext.Provider value={{ workspaceId, memberships, isLoading, error, switchWorkspace }}>
      {children}
    </WorkspaceContext.Provider>
  );
};

export const useWorkspace = (): WorkspaceContextType => {
  const context = useContext(WorkspaceContext);
  if (context === undefined) {
    throw new Error('useWorkspace must be used within a WorkspaceProvider');
  }
  return context;
};
