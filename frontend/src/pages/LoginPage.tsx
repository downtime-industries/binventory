import { useState, useEffect } from 'react';
import { useQuery } from 'react-query';
import { useLocation, Link } from 'react-router-dom';
import { authAPI } from '../api/api';
import { Button, TextField } from '../components/ui';
import AuthLayout, { FormError } from '../layouts/AuthLayout';
import { errorMessage } from '../lib/errors';
import { pathAfterSignIn } from '../lib/afterSignIn';

const LoginPage = () => {
  const location = useLocation();
  const { data: methods } = useQuery('sign-in-methods', authAPI.getMethods, { staleTime: Infinity });
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [needsCode, setNeedsCode] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  // Handle GitHub OAuth callback
  useEffect(() => {
    const searchParams = new URLSearchParams(location.search);
    const token = searchParams.get('access_token');

    if (token) {
      authAPI.handleCallback(token);
      // Full reload (not navigate()) so WorkspaceProvider re-mounts and
      // resolves the workspace instead of staying stuck on the "no token
      // yet" state it captured at initial page load.
      window.location.href = pathAfterSignIn();
    }
  }, [location.search]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setIsSubmitting(true);
    try {
      await authAPI.loginWithPassword(email, password, code);
      window.location.href = pathAfterSignIn();
    } catch (err: any) {
      // The password was right, and the account has two-factor sign-in.
      if (err?.response?.status === 403 && !needsCode) setNeedsCode(true);
      else setError(errorMessage(err, "Couldn't sign you in. Please try again."));
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <AuthLayout title="Sign in" description="Know what you own and where it lives.">
      {location.search === '?deleted' && (
        <p role="status" className="mb-6 rounded border border-green px-3 py-2 text-sm">
          Your account is deleted.
        </p>
      )}
      <form onSubmit={handleSubmit} className="space-y-4">
        {error && <FormError>{error}</FormError>}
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
          label="password"
          type="password"
          autoComplete="current-password"
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        {needsCode && (
          <TextField
            id="code"
            label="code from your authenticator app, or a recovery code"
            autoComplete="one-time-code"
            autoFocus
            required
            value={code}
            onChange={(e) => setCode(e.target.value)}
          />
        )}
        <Button type="submit" variant="primary" disabled={isSubmitting} className="w-full">
          {isSubmitting ? 'signing in…' : 'sign in'}
        </Button>
      </form>

      {methods?.github && (
        <Button onClick={() => authAPI.login()} className="mt-3 w-full">
          <svg className="h-4 w-4" fill="currentColor" viewBox="0 0 24 24" aria-hidden>
            <path d="M12 0c-6.626 0-12 5.373-12 12 0 5.302 3.438 9.8 8.207 11.387.599.111.793-.261.793-.577v-2.234c-3.338.726-4.033-1.416-4.033-1.416-.546-1.387-1.333-1.756-1.333-1.756-1.089-.745.083-.729.083-.729 1.205.084 1.839 1.237 1.839 1.237 1.07 1.834 2.807 1.304 3.492.997.107-.775.418-1.305.762-1.604-2.665-.305-5.467-1.334-5.467-5.931 0-1.311.469-2.381 1.236-3.221-.124-.303-.535-1.524.117-3.176 0 0 1.008-.322 3.301 1.23.957-.266 1.983-.399 3.003-.404 1.02.005 2.047.138 3.006.404 2.291-1.552 3.297-1.23 3.297-1.23.653 1.653.242 2.874.118 3.176.77.84 1.235 1.911 1.235 3.221 0 4.609-2.807 5.624-5.479 5.921.43.372.823 1.102.823 2.222v3.293c0 .319.192.694.801.576 4.765-1.589 8.199-6.086 8.199-11.386 0-6.627-5.373-12-12-12z" />
          </svg>
          sign in with GitHub
        </Button>
      )}

      <p className="mt-8 text-sm text-muted">
        New here?{' '}
        <Link to="/register" className="link">
          Create an account
        </Link>
      </p>
    </AuthLayout>
  );
};

export default LoginPage;
