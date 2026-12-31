import { useEffect, useState } from 'react';
import { Navigate, useNavigate, useParams } from 'react-router-dom';
import { labelsAPI, workspacesAPI } from '../api/api';
import { getDeskToken } from '../api/desk';
import { Button, ButtonLink } from '../components/ui';
import AuthLayout from '../layouts/AuthLayout';
import { forgetDestination, rememberDestination } from '../lib/afterSignIn';
import { locationPath } from '../lib/links';

const open = async (kind: 'place' | 'item', id: number) => {
  if (kind === 'item') {
    const { workspace_id } = await labelsAPI.openItem(id);
    return { workspace_id, path: `/items?item=${id}` };
  }
  const place = await labelsAPI.open(id);
  return { workspace_id: place.workspace_id, path: locationPath(place) };
};

// Where a QR label leads. It finds the place or item whichever workspace is open,
// after signing in if need be.
const ScanPage = ({ kind }: { kind: 'place' | 'item' }) => {
  const { id = '' } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const [problem, setProblem] = useState<'missing' | 'unreachable' | null>(null);
  const isLoggedIn = !!localStorage.getItem('token');
  // Scanned with the camera app of a front desk tablet.
  const isDesk = !isLoggedIn && !!getDeskToken();

  useEffect(() => {
    if (isDesk) return;
    // Straight away: an expired session can redirect to sign-in at any moment.
    rememberDestination(`/${kind === 'item' ? 'i' : 'p'}/${id}`);
    if (!isLoggedIn) return;
    let cancelled = false;
    open(kind, Number(id))
      .then(({ workspace_id, path }) => {
        if (cancelled) return;
        forgetDestination();
        if (localStorage.getItem('workspaceId') === String(workspace_id)) {
          navigate(path, { replace: true });
        } else {
          workspacesAPI.switchTo(workspace_id);
          // Full reload so nothing from the other workspace is left on screen.
          window.location.replace(path);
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
  }, [kind, id, isDesk, isLoggedIn, navigate]);

  if (isDesk) return <Navigate to={kind === 'item' ? `/desk?item=${id}` : '/desk'} replace />;
  if (!isLoggedIn) return <Navigate to="/login" replace />;

  if (problem === 'missing') {
    return (
      <AuthLayout title="This label doesn't open anything">
        <p className="mb-6 text-muted">
          The {kind} it was printed for was deleted, or it's in an inventory you don't have access to.
        </p>
        <ButtonLink to={kind === 'item' ? '/items' : '/locations'}>see your {kind}s</ButtonLink>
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
