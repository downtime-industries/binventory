import { useEffect, useState } from 'react';
import { useMutation, useQuery } from 'react-query';
import { Link, useParams } from 'react-router-dom';
import { joinLinkAPI, workspacesAPI } from '../api/api';
import { Button, TextField } from '../components/ui';
import AuthLayout, { FormError } from '../layouts/AuthLayout';
import { forgetDestination, rememberDestination } from '../lib/afterSignIn';
import { errorMessage } from '../lib/errors';

// Where the link for borrowers leads: straight in for someone signed in, or an
// account first for someone new.
const JoinPage = () => {
  const { token = '' } = useParams<{ token: string }>();
  const isLoggedIn = !!localStorage.getItem('token');
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');

  useEffect(() => {
    // An expired session goes to sign-in, and should come back here after.
    if (isLoggedIn) rememberDestination(`/join/${token}`);
  }, [isLoggedIn, token]);

  const { data, error, refetch } = useQuery(['join', token], () => joinLinkAPI.preview(token), { retry: false });
  const join = useMutation<number, any, void>(
    () => joinLinkAPI.join(token, isLoggedIn ? { name } : { name, email, password }),
    {
      onSuccess: (workspaceId) => {
        forgetDestination();
        workspacesAPI.switchTo(workspaceId);
        // Full reload so WorkspaceContext picks up the new membership.
        window.location.href = '/';
      },
    }
  );

  if (error) {
    const missing = (error as any)?.response?.status === 404;
    return (
      <AuthLayout title={missing ? "This link doesn't work any more" : "Couldn't open this link"}>
        {missing ? (
          <p className="text-muted">It was turned off or replaced. Ask the people who run this for the new one.</p>
        ) : (
          <Button onClick={() => refetch()}>try again</Button>
        )}
      </AuthLayout>
    );
  }
  if (!data) return <AuthLayout title="Opening…">{null}</AuthLayout>;

  return (
    <AuthLayout
      title={data.workspace_name ? `Join ${data.workspace_name}` : 'Join as a borrower'}
      description="You can look around, check things out and bring them back."
    >
      <form
        onSubmit={(e) => {
          e.preventDefault();
          join.mutate();
        }}
        className="space-y-4"
      >
        {join.isError && (
          <FormError>{errorMessage(join.error, "Couldn't join. Please try again.")}</FormError>
        )}
        <TextField
          id="name"
          label="your name"
          autoComplete="name"
          required
          maxLength={100}
          hint="Shown to the people who run this when you borrow something."
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        {!isLoggedIn && (
          <>
            <TextField
              id="email"
              label="email"
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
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
          </>
        )}
        <Button type="submit" variant="primary" disabled={join.isLoading} className="w-full">
          {join.isLoading ? 'joining…' : isLoggedIn ? 'join' : 'create account and join'}
        </Button>
      </form>
      {!isLoggedIn && (
        <p className="mt-8 text-sm text-muted">
          Already have an account?{' '}
          <Link to="/login" onClick={() => rememberDestination(`/join/${token}`)} className="link">
            Sign in
          </Link>
          , and you'll come back here.
        </p>
      )}
    </AuthLayout>
  );
};

export default JoinPage;
