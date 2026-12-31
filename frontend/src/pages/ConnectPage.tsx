import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { connectedAppsAPI } from '../api/api';
import { Button, ButtonLink, Card, CardHeader, Field } from '../components/ui';
import { useWorkspace } from '../context/WorkspaceContext';
import { useMe } from '../hooks/useMe';
import AuthLayout, { FormError } from '../layouts/AuthLayout';
import { forgetDestination, rememberDestination } from '../lib/afterSignIn';
import { errorMessage } from '../lib/errors';
import type { ConnectRequest } from '../types';

// Where an app such as Claude or ChatGPT sends someone to let it in.
const ConnectPage = () => {
  const [params] = useSearchParams();
  const request = params.get('request') ?? '';
  const refused = params.get('problem');

  const isLoggedIn = !!localStorage.getItem('token');
  const { data: me } = useMe();
  const { memberships, workspaceId, isLoading, error: workspaceError } = useWorkspace();

  const [app, setApp] = useState<ConnectRequest | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [chosen, setChosen] = useState<number | null>(null);
  const [readOnly, setReadOnly] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isDone, setIsDone] = useState(false);

  useEffect(() => {
    if (refused || !request) return;
    // Straight away: an expired session can redirect to sign-in at any moment.
    rememberDestination(`/connect?request=${request}`);
    connectedAppsAPI
      .previewRequest(request)
      .then(setApp)
      .catch((err) => {
        if (err?.response?.status === 404) forgetDestination();
        setProblem(errorMessage(err, "Couldn't open this request. Check your connection, then start again from the app."));
      });
  }, [request, refused]);

  if (refused || problem || !request) {
    return (
      <AuthLayout title="This app can't connect">
        <p className="mb-6 break-words text-muted">
          {refused ? `Binventory refused the request: ${refused}.` : problem || 'Start again from the app you want to connect.'}
        </p>
        <ButtonLink to="/">go to your inventory</ButtonLink>
      </AuthLayout>
    );
  }

  if (isDone) {
    return (
      <AuthLayout title="Connected">
        <p className="mb-6 text-muted">
          Go back to the app to carry on. You can disconnect it at any time on the agent access page.
        </p>
        <ButtonLink to="/mcp-access">agent access</ButtonLink>
      </AuthLayout>
    );
  }

  if (!app || (isLoggedIn && isLoading)) return <AuthLayout title="Opening the request…">{null}</AuthLayout>;

  const workspace = chosen ?? workspaceId;

  const handleApprove = async () => {
    if (!workspace) return;
    setSubmitError(null);
    setIsSubmitting(true);
    try {
      const url = await connectedAppsAPI.approve(request, workspace, readOnly);
      forgetDestination();
      setIsDone(true);
      window.location.href = url;
    } catch (err: any) {
      setSubmitError(errorMessage(err, "Couldn't connect the app. Please try again."));
      setIsSubmitting(false);
    }
  };

  const handleCancel = () => {
    forgetDestination();
    window.location.href = app.cancel_url;
  };

  const switchAccount = () => {
    localStorage.removeItem('token');
    localStorage.removeItem('workspaceId');
    window.location.href = '/login';
  };

  return (
    <AuthLayout title="Connect an app" description="It wants to use the inventory in your Binventory account.">
      <Card>
        <CardHeader title={<span className="break-words py-2 [overflow-wrap:anywhere]">{app.host ?? app.name}</span>} />
        <dl className="space-y-3 px-5 py-4 text-sm">
          {app.host && (
            <div>
              <dt className="text-label text-muted">calls itself</dt>
              <dd className="break-words">{app.name}</dd>
            </div>
          )}
          <div>
            <dt className="text-label text-muted">sends you back to</dt>
            <dd className="break-all">{app.is_local ? `an app on this computer (${app.returns_to})` : app.returns_to}</dd>
          </div>
          <div>
            <dt className="text-label text-muted">will be able to</dt>
            <dd>
              {app.wants_write && !readOnly
                ? 'see, add, change and delete items and places'
                : 'see items and places, but not change them'}
            </dd>
          </div>
        </dl>
      </Card>

      {(!app.host || app.is_local) && (
        <p className="mt-4 rounded border border-control px-3 py-2 text-sm">
          {app.host
            ? 'Only continue if you just started this from an app on this computer.'
            : "The app chose this name itself, and Binventory can't check it. Only continue if you just started this."}
        </p>
      )}

      {isLoggedIn ? (
        <div className="mt-6 space-y-4">
          {workspaceError && <FormError>{workspaceError}</FormError>}
          {memberships.length > 1 && (
            <Field id="connect-workspace" label="workspace">
              <select
                id="connect-workspace"
                className="input"
                value={workspace ?? ''}
                onChange={(e) => setChosen(Number(e.target.value))}
              >
                {memberships.map((m) => (
                  <option key={m.workspace.id} value={m.workspace.id}>
                    {m.workspace.name}
                  </option>
                ))}
              </select>
            </Field>
          )}
          {app.wants_write && (
            <label className="flex min-h-[40px] cursor-pointer items-center gap-3 text-sm">
              <input
                type="checkbox"
                className="h-4 w-4 flex-none accent-green"
                checked={readOnly}
                onChange={(e) => setReadOnly(e.target.checked)}
              />
              read only: don't let it change anything
            </label>
          )}
          {submitError && <FormError>{submitError}</FormError>}
          <div className="grid grid-cols-2 gap-3">
            <Button onClick={handleCancel} disabled={isSubmitting}>
              cancel
            </Button>
            <Button variant="primary" onClick={handleApprove} disabled={isSubmitting || !workspace}>
              {isSubmitting ? 'connecting…' : 'connect'}
            </Button>
          </div>
          <p className="break-words text-sm text-muted">
            Signed in as {me?.email ?? me?.username ?? '…'}.{' '}
            <button type="button" className="link" onClick={switchAccount}>
              Use another account
            </button>
          </p>
        </div>
      ) : (
        <div className="mt-6 space-y-3">
          <p className="text-sm text-muted">Sign in first. You'll come back here to decide.</p>
          <ButtonLink to="/login" variant="primary" className="w-full">
            sign in
          </ButtonLink>
          <ButtonLink to="/register" className="w-full">
            create an account
          </ButtonLink>
        </div>
      )}
    </AuthLayout>
  );
};

export default ConnectPage;
