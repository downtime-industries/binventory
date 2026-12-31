import { useEffect, useState } from 'react';
import { Navigate, useNavigate, useParams } from 'react-router-dom';
import { labelsAPI, workspacesAPI } from '../api/api';
import { Button, ButtonLink } from '../components/ui';
import AuthLayout from '../layouts/AuthLayout';
import { forgetDestination, rememberDestination } from '../lib/afterSignIn';
import { locationPath } from '../lib/links';

// Where a QR label leads. It finds the place whichever workspace is open,
// after signing in if need be.
const ScanPage = () => {
  const { id = '' } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const [problem, setProblem] = useState<'missing' | 'unreachable' | null>(null);
  const isLoggedIn = !!localStorage.getItem('token');

  useEffect(() => {
    // Straight away: an expired session can redirect to sign-in at any moment.
    rememberDestination(`/p/${id}`);
    if (!isLoggedIn) return;
    let cancelled = false;
    labelsAPI
      .open(Number(id))
      .then((place) => {
        if (cancelled) return;
        forgetDestination();
        if (localStorage.getItem('workspaceId') === String(place.workspace_id)) {
          navigate(locationPath(place), { replace: true });
        } else {
          workspacesAPI.switchTo(place.workspace_id);
          // Full reload so nothing from the other workspace is left on screen.
          window.location.replace(locationPath(place));
        }
      })
      .catch((err) => {
        if (cancelled) return;
        const missing = [404, 422].includes(err?.response?.status);
        setProblem(missing ? 'missing' : 'unreachable');
        if (missing) forgetDestination();
      });
    return () => {
      cancelled = true;
    };
  }, [id, isLoggedIn, navigate]);

  if (!isLoggedIn) return <Navigate to="/login" replace />;

  if (problem === 'missing') {
    return (
      <AuthLayout title="This label doesn't open anything">
        <p className="mb-6 text-muted">
          The place it was printed for was deleted, or it's in an inventory you don't have access to.
        </p>
        <ButtonLink to="/locations">see your places</ButtonLink>
      </AuthLayout>
    );
  }

  if (problem) {
    return (
      <AuthLayout title="Couldn't open this label">
        <p className="mb-6 text-muted">Check your connection and try again.</p>
        <Button onClick={() => window.location.reload()}>try again</Button>
      </AuthLayout>
    );
  }

  return <AuthLayout title="Opening…">{null}</AuthLayout>;
};

export default ScanPage;
