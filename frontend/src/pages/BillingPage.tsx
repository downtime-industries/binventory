import { useEffect, useState } from 'react';
import { Navigate, useSearchParams } from 'react-router-dom';
import { authAPI } from '../api/api';
import { ButtonLink } from '../components/ui';
import { useWorkspace } from '../context/WorkspaceContext';
import AuthLayout from '../layouts/AuthLayout';
import { errorMessage } from '../lib/errors';
import { forgetDestination, rememberDestination } from '../lib/afterSignIn';
import { MARKETING_URL } from '../lib/marketing';

// Plans are sold on the marketing site. This hands it a signed note of who is
// paying and for which workspace, so a payment always lands in the right one.
const BillingPage = () => {
  const [params] = useSearchParams();
  const plan = params.get('plan') ?? '';
  const { workspaceId, isLoading, error: workspaceError } = useWorkspace();
  const [error, setError] = useState<string | null>(null);
  const isLoggedIn = !!localStorage.getItem('token');

  useEffect(() => {
    if (!MARKETING_URL) return;
    // Before asking for the token: an expired session redirects to sign-in.
    rememberDestination(plan ? `/billing?plan=${encodeURIComponent(plan)}` : '/billing');
    if (!isLoggedIn || isLoading || !workspaceId) return;

    authAPI
      .getBillingToken()
      .then((token) => {
        forgetDestination();
        const query = new URLSearchParams(plan ? { token, plan } : { token });
        // replace, so the back button doesn't land here and bounce forward again.
        window.location.replace(`${MARKETING_URL}/?${query}#pricing`);
      })
      .catch((err) => {
        if (err?.response?.status === 401) return;
        forgetDestination();
        setError(
          err?.response?.status === 403
            ? "Only the workspace's owner can manage its plan."
            : errorMessage(err, "Couldn't open billing. Please try again.")
        );
      });
  }, [plan, isLoggedIn, isLoading, workspaceId]);

  if (!MARKETING_URL) return <Navigate to="/" replace />;
  // Someone choosing a plan is more likely to be new here.
  if (!isLoggedIn) return <Navigate to={plan ? '/register' : '/login'} replace />;

  const problem = error ?? workspaceError;
  return problem ? (
    <AuthLayout title="Billing didn't open">
      <p className="mb-6 text-muted">{problem}</p>
      <ButtonLink to="/">go to your inventory</ButtonLink>
    </AuthLayout>
  ) : (
    <AuthLayout title="Opening billing…">{null}</AuthLayout>
  );
};

export default BillingPage;
