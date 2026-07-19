import { useState } from 'react';
import { ChevronDownIcon } from '@heroicons/react/24/outline';
import { useWorkspace } from '../../context/WorkspaceContext';

const WorkspaceSwitcher = () => {
  const { workspaceId, memberships, switchWorkspace } = useWorkspace();
  const [isOpen, setIsOpen] = useState(false);

  // Nothing to switch between yet - keep the header uncluttered until a
  // second membership actually exists (e.g. via an accepted invite).
  if (memberships.length <= 1) return null;

  const current = memberships.find((m) => m.workspace.id === workspaceId);

  return (
    <div className="relative">
      <button
        onClick={() => setIsOpen((prev) => !prev)}
        className="flex items-center gap-1 px-3 py-2 rounded-md text-sm font-medium text-gray-700 dark:text-gray-200 hover:bg-gray-100 dark:hover:bg-gray-700 transition-colors"
      >
        <span className="max-w-[10rem] truncate">{current?.workspace.name || 'Select workspace'}</span>
        <ChevronDownIcon className="h-4 w-4 flex-shrink-0" />
      </button>

      {isOpen && (
        <>
          <div className="fixed inset-0 z-10" onClick={() => setIsOpen(false)} />
          <div className="absolute right-0 z-20 mt-1 w-56 bg-white dark:bg-gray-800 rounded-md shadow-lg ring-1 ring-black ring-opacity-5 py-1">
            {memberships.map((m) => (
              <button
                key={m.workspace.id}
                onClick={() => {
                  setIsOpen(false);
                  if (m.workspace.id !== workspaceId) switchWorkspace(m.workspace.id);
                }}
                className={`w-full text-left px-4 py-2 text-sm truncate hover:bg-gray-100 dark:hover:bg-gray-700 ${
                  m.workspace.id === workspaceId
                    ? 'font-semibold text-blue-600 dark:text-blue-400'
                    : 'text-gray-700 dark:text-gray-200'
                }`}
              >
                {m.workspace.name}
              </button>
            ))}
          </div>
        </>
      )}
    </div>
  );
};

export default WorkspaceSwitcher;
