import { useWorkspace } from '../context/WorkspaceContext';

// What this person is in the open workspace. The server decides what they may
// do; this only keeps things they can't use off the screen.
export const useRole = () => {
  const { memberships, workspaceId } = useWorkspace();
  const role = memberships.find((m) => m.workspace.id === workspaceId)?.role;
  return { isOwner: role === 'owner', isBorrower: role === 'borrower' };
};
