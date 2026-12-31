import { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { claimsAPI, workspacesAPI } from '../api/api';
import { Button, ButtonLink, Card, CardHeader } from '../components/ui';
import AuthLayout, { FormError } from '../layouts/AuthLayout';
import { errorMessage } from '../lib/errors';
import { formatDateTime, plural } from '../lib/format';
import { forgetDestination, rememberDestination } from '../lib/afterSignIn';
import type { ClaimPreview } from '../types';

const PROBLEM = {
  claimed: {
    title: 'Already claimed',
    text: 'This inventory belongs to someone. If that is you, it is in your account. If not, ask its owner to invite you.',
  },
  expired: {
    title: 'This link has expired',
    text: 'Nobody claimed the inventory in time, so it can no longer be kept. Ask your agent to start a new one.',
  },
  missing: {
    title: "This link doesn't work",
    text: 'Check that you have the whole link, or ask your agent for it again. Unclaimed inventories are deleted when they expire.',
  },
};

const ClaimPage = () => {
  const { token = '' } = useParams<{ token: string }>();
  const [preview, setPreview] = useState<ClaimPreview | null>(null);
  const [problem, setProblem] = useState<keyof typeof PROBLEM | 'unreachable' | null>(null);
  const [endAccess, setEndAccess] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const isLoggedIn = !!localStorage.getItem('token');

  useEffect(() => {
    // Straight away: an expired session can redirect to sign-in at any moment.
    rememberDestination(`/claim/${token}`);
    claimsAPI
      .preview(token)
      .then((result) => {
        setPreview(result);
        if (result.status !== 'valid') {
          setProblem(result.status);
          forgetDestination();
        }
      })
      .catch((err) => {
        const missing = err?.response?.status === 404;
        setProblem(missing ? 'missing' : 'unreachable');
        if (missing) forgetDestination();
      });
  }, [token]);

  const handleClaim = async () => {
    setSubmitError(null);
    setIsSubmitting(true);
    try {
      const { workspace_id } = await claimsAPI.claim(token, !endAccess);
      forgetDestination();
      workspacesAPI.switchTo(workspace_id);
      // Full reload so WorkspaceContext fetches the new membership.
      window.location.href = '/';
    } catch (err: any) {
      setSubmitError(errorMessage(err, "Couldn't claim the inventory. Please try again."));
      setIsSubmitting(false);
    }
  };

  if (problem === 'unreachable') {
    return (
      <AuthLayout title="Couldn't open this link">
        <p className="mb-6 text-muted">Check your connection and try again.</p>
        <Button onClick={() => window.location.reload()}>try again</Button>
      </AuthLayout>
    );
  }

  if (problem) {
    return (
      <AuthLayout title={PROBLEM[problem].title}>
        <p className="mb-6 text-muted">{PROBLEM[problem].text}</p>
        <ButtonLink to="/">{isLoggedIn ? 'go to your inventory' : 'sign in'}</ButtonLink>
      </AuthLayout>
    );
  }

  if (!preview) return <AuthLayout title="Opening your inventory…">{null}</AuthLayout>;

  const more = preview.item_count - preview.item_names.length;

  return (
    <AuthLayout
      title="Keep this inventory"
      description={`An agent started it for you. Unless you claim it, it is deleted on ${formatDateTime(preview.expires_at)}.`}
    >
      <Card tone="green">
        <CardHeader title={<span className="break-words py-2 [overflow-wrap:anywhere]">{preview.inventory_name}</span>} />
        <div className="px-5 py-4">
          <p className="text-label text-muted">
            {preview.item_count === 0 ? 'Nothing in it yet' : plural(preview.item_count, 'item')}
          </p>
          {preview.item_names.length > 0 && (
            <ul className="mt-2 space-y-1">
              {preview.item_names.map((name, i) => (
                <li key={i} className="truncate" title={name}>
                  {name}
                </li>
              ))}
              {more > 0 && <li className="text-muted">and {more} more</li>}
            </ul>
          )}
        </div>
      </Card>

      {isLoggedIn ? (
        <div className="mt-6 space-y-4">
          <p className="text-sm text-muted">
            The agent that started this inventory keeps read and write access to it after you claim it. You can end that
            now, or later on the agent access page.
          </p>
          <label className="flex min-h-[40px] cursor-pointer items-center gap-3 text-sm">
            <input
              type="checkbox"
              className="h-4 w-4 flex-none accent-green"
              checked={endAccess}
              onChange={(e) => setEndAccess(e.target.checked)}
            />
            end the agent's access when I claim it
          </label>
          {submitError && <FormError>{submitError}</FormError>}
          <Button variant="primary" onClick={handleClaim} disabled={isSubmitting} className="w-full">
            {isSubmitting ? 'claiming…' : 'claim inventory'}
          </Button>
        </div>
      ) : (
        <div className="mt-6 space-y-3">
          <p className="text-sm text-muted">You need an account to keep it. You'll come back here afterwards to claim it.</p>
          <ButtonLink to="/register" variant="primary" className="w-full">
            create an account
          </ButtonLink>
          <ButtonLink to="/login" className="w-full">
            sign in
          </ButtonLink>
        </div>
      )}
    </AuthLayout>
  );
};

export default ClaimPage;
