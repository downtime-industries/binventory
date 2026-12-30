import { useWorkspace } from '../../context/WorkspaceContext';

const WorkspaceSwitcher = () => {
  const { workspaceId, memberships, switchWorkspace } = useWorkspace();

  // Nothing to switch between until a second membership exists (e.g. via an
  // accepted invite).
  if (memberships.length <= 1) return null;

  return (
    <label className="block">
      <span className="mb-1.5 block text-label text-muted">workspace</span>
      <select
        value={workspaceId ?? ''}
        onChange={(e) => switchWorkspace(Number(e.target.value))}
        className="input text-sm"
      >
        {memberships.map((m) => (
          <option key={m.workspace.id} value={m.workspace.id}>
            {m.workspace.name}
          </option>
        ))}
      </select>
    </label>
  );
};

export default WorkspaceSwitcher;
