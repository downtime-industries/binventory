import { useState, useEffect } from 'react';
import { useParams, Link } from 'react-router-dom';
import { invitationsAPI } from '../api/api';
import { Button, TextField } from '../components/ui';
import AuthLayout, { FormError } from '../layouts/AuthLayout';
import { errorMessage } from '../lib/errors';
import type { InvitationPreview } from '../types';

const InviteAcceptPage = () => {
  const { token = '' } = useParams<{ token: string }>();
  const [preview, setPreview] = useState<InvitationPreview | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [name, setName] = useState('');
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

  const handleAccept = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitError(null);
    setIsSubmitting(true);
    try {
      await invitationsAPI.accept(token, name, isLoggedIn ? undefined : password);
      // Full reload so WorkspaceContext re-fetches memberships including
      // the one just joined - it only fetches once on initial app load.
      window.location.href = '/';
    } catch (err: any) {
      setSubmitError(errorMessage(err, "Couldn't accept the invitation. Please try again."));
      setIsSubmitting(false);
    }
  };

  if (isLoading) return <AuthLayout title="Opening your invitation…">{null}</AuthLayout>;

  if (loadError || !preview?.valid) {
    return (
      <AuthLayout title="This invitation doesn't work">
        <p className="text-muted">
          {loadError ?? 'It has expired or was already used.'} Ask whoever sent it for a new link.
        </p>
      </AuthLayout>
    );
  }

  const nameField = (
    <TextField
      id="name"
      label="your name"
      autoComplete="name"
      maxLength={100}
      required={preview.role === 'borrower'}
      hint="Shown to the people who run this when you borrow something."
      value={name}
      onChange={(e) => setName(e.target.value)}
    />
  );

  return (
    <AuthLayout
      title={`Join ${preview.workspace_name}`}
      description={`You've been invited as ${preview.role === 'owner' ? 'an owner' : `a ${preview.role}`}, for ${preview.email}.${
        preview.role === 'borrower' ? ' You can look around, check things out and bring them back.' : ''
      }`}
    >
      {submitError && (
        <div className="mb-4">
          <FormError>{submitError}</FormError>
        </div>
      )}

      {isLoggedIn ? (
        <form onSubmit={handleAccept} className="space-y-4">
          {nameField}
          <Button type="submit" variant="primary" disabled={isSubmitting} className="w-full">
            {isSubmitting ? 'joining…' : 'join workspace'}
          </Button>
        </form>
      ) : preview.account_exists ? (
        <p className="text-muted">
          You already have an account for this email.{' '}
          <Link to="/login" className="link">
            Sign in
          </Link>
          , then open this link again to join.
        </p>
      ) : (
        <form onSubmit={handleAccept} className="space-y-4">
          {nameField}
          <TextField
            id="password"
            label="choose a password"
            type="password"
            autoComplete="new-password"
            required
            minLength={8}
            hint="At least 8 characters."
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          <Button type="submit" variant="primary" disabled={isSubmitting} className="w-full">
            {isSubmitting ? 'joining…' : 'create account and join'}
          </Button>
        </form>
      )}
    </AuthLayout>
  );
};

export default InviteAcceptPage;
