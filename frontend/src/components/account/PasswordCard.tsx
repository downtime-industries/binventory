import { useState } from 'react';
import { authAPI } from '../../api/api';
import { FormError } from '../../layouts/AuthLayout';
import { errorMessage } from '../../lib/errors';
import { Button, Card, CardHeader, TextField } from '../ui';

const PasswordCard = () => {
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [isSaved, setIsSaved] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setIsSaved(false);
    setIsSaving(true);
    try {
      await authAPI.changePassword(current, next);
      setCurrent('');
      setNext('');
      setIsSaved(true);
    } catch (err: any) {
      setError(errorMessage(err, "Couldn't change your password. Please try again."));
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <Card>
      <CardHeader title="password" />
      <form onSubmit={handleSubmit} className="space-y-5 p-5">
        <p className="text-muted">Changing it signs you out everywhere else. Connected agents keep working.</p>
        {error && <FormError>{error}</FormError>}
        <div className="grid max-w-2xl gap-4 sm:grid-cols-2">
          <TextField
            id="current-password"
            label="current password"
            type="password"
            autoComplete="current-password"
            required
            value={current}
            onChange={(e) => setCurrent(e.target.value)}
          />
          <TextField
            id="new-password"
            label="new password"
            type="password"
            autoComplete="new-password"
            minLength={8}
            required
            value={next}
            onChange={(e) => setNext(e.target.value)}
          />
        </div>
        <div className="flex flex-wrap items-center gap-4">
          <Button type="submit" disabled={isSaving}>
            {isSaving ? 'changing…' : 'change password'}
          </Button>
          <span role="status" className="text-sm">
            {isSaved && 'Password changed.'}
          </span>
        </div>
      </form>
    </Card>
  );
};

export default PasswordCard;
