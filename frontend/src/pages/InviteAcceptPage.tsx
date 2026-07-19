import { useState, useEffect } from 'react';
import { useParams, Link } from 'react-router-dom';
import { invitationsAPI } from '../api/api';
import type { InvitationPreview } from '../types';

const InviteAcceptPage = () => {
  const { token = '' } = useParams<{ token: string }>();
  const [preview, setPreview] = useState<InvitationPreview | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [password, setPassword] = useState('');
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const isLoggedIn = !!localStorage.getItem('token');

  useEffect(() => {
    invitationsAPI
      .preview(token)
      .then(setPreview)
      .catch(() => setLoadError('This invitation could not be found.'))
      .finally(() => setIsLoading(false));
  }, [token]);

  const handleAccept = async (e?: React.FormEvent) => {
    e?.preventDefault();
    setSubmitError(null);
    setIsSubmitting(true);
    try {
      await invitationsAPI.accept(token, isLoggedIn ? undefined : password);
      // Full reload so WorkspaceContext re-fetches memberships including
      // the one just joined - it only fetches once on initial app load.
      window.location.href = '/';
    } catch (err: any) {
      setSubmitError(err?.response?.data?.detail || 'Failed to accept the invitation.');
      setIsSubmitting(false);
    }
  };

  return (
    <div className="flex items-center justify-center min-h-[80vh]">
      <div className="max-w-md w-full bg-white dark:bg-gray-800 rounded-lg shadow-md p-8">
        <h1 className="text-2xl font-bold text-gray-900 dark:text-white text-center">
          Workspace Invitation
        </h1>

        {isLoading ? (
          <p className="mt-6 text-center text-gray-500 dark:text-gray-400">Loading...</p>
        ) : loadError || !preview ? (
          <p className="mt-6 text-center text-red-600 dark:text-red-400">{loadError}</p>
        ) : !preview.valid ? (
          <p className="mt-6 text-center text-red-600 dark:text-red-400">
            This invitation has expired or was already used.
          </p>
        ) : (
          <div className="mt-6">
            <p className="text-center text-gray-600 dark:text-gray-300">
              You've been invited to join <strong>{preview.workspace_name}</strong> as a{' '}
              <strong>{preview.role}</strong>, for <strong>{preview.email}</strong>.
            </p>

            {submitError && (
              <p className="mt-4 text-sm text-red-600 dark:text-red-400 text-center">{submitError}</p>
            )}

            {isLoggedIn ? (
              <button
                onClick={() => handleAccept()}
                disabled={isSubmitting}
                className="mt-6 w-full btn btn-primary justify-center disabled:opacity-50"
              >
                {isSubmitting ? 'Joining...' : `Join ${preview.workspace_name}`}
              </button>
            ) : preview.account_exists ? (
              <p className="mt-6 text-center text-sm text-gray-600 dark:text-gray-400">
                You already have an account for this email.{' '}
                <Link to="/login" className="text-blue-600 dark:text-blue-400 hover:underline">
                  Log in
                </Link>{' '}
                and open this link again to join.
              </p>
            ) : (
              <form onSubmit={handleAccept} className="mt-6 space-y-4">
                <div>
                  <label htmlFor="password" className="block text-sm font-medium text-gray-700 dark:text-gray-300">
                    Choose a password
                  </label>
                  <input
                    id="password"
                    type="password"
                    required
                    minLength={8}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    className="mt-1 block w-full rounded-md border-gray-300 shadow-sm focus:border-blue-500 focus:ring-blue-500 dark:bg-gray-700 dark:border-gray-600 dark:text-white"
                  />
                </div>
                <button
                  type="submit"
                  disabled={isSubmitting}
                  className="w-full btn btn-primary justify-center disabled:opacity-50"
                >
                  {isSubmitting ? 'Joining...' : 'Create account & join'}
                </button>
              </form>
            )}
          </div>
        )}
      </div>
    </div>
  );
};

export default InviteAcceptPage;
