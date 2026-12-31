import { useState } from 'react';
import { Link } from 'react-router-dom';
import { authAPI } from '../api/api';
import { Button, TextField } from '../components/ui';
import AuthLayout, { FormError } from '../layouts/AuthLayout';
import { errorMessage } from '../lib/errors';
import { pathAfterSignIn } from '../lib/pendingClaim';

const RegisterPage = () => {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setIsSubmitting(true);
    try {
      await authAPI.register(email, password);
      // Full reload (not navigate()) so WorkspaceProvider re-mounts and
      // resolves the freshly-created workspace instead of staying stuck on
      // the "no token yet" state it captured at initial page load.
      window.location.href = pathAfterSignIn();
    } catch (err: any) {
      setError(errorMessage(err, "Couldn't create your account. Please try again."));
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <AuthLayout title="Create an account" description="You get your own workspace to start filling.">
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
          autoComplete="new-password"
          required
          minLength={8}
          hint="At least 8 characters."
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        <Button type="submit" variant="primary" disabled={isSubmitting} className="w-full">
          {isSubmitting ? 'creating account…' : 'create account'}
        </Button>
      </form>

      <p className="mt-8 text-sm text-muted">
        Already have one?{' '}
        <Link to="/login" className="link">
          Sign in
        </Link>
      </p>
    </AuthLayout>
  );
};

export default RegisterPage;
