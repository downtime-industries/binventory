import { useState } from 'react';
import { useQueryClient } from 'react-query';
import { authAPI } from '../../api/api';
import { FormError } from '../../layouts/AuthLayout';
import { errorMessage } from '../../lib/errors';
import type { Me, TwoFactorSetup } from '../../types';
import CopyField from '../common/CopyField';
import { Button, Card, CardHeader, TextField } from '../ui';

const TwoFactorCard = ({ me }: { me: Me }) => {
  const queryClient = useQueryClient();
  const [step, setStep] = useState<'closed' | 'password' | 'scan' | 'saveCodes' | 'turnOff'>('closed');
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [setup, setSetup] = useState<TwoFactorSetup | null>(null);
  const [recoveryCodes, setRecoveryCodes] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [isBusy, setIsBusy] = useState(false);

  const close = () => {
    setStep('closed');
    setPassword('');
    setCode('');
    setSetup(null);
    setRecoveryCodes([]);
    setError(null);
  };

  const submit = (action: () => Promise<void>) => async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setIsBusy(true);
    try {
      await action();
    } catch (err: any) {
      setError(errorMessage(err, "That didn't work. Please try again."));
    } finally {
      setIsBusy(false);
    }
  };

  const handlePassword = submit(async () => {
    setSetup(await authAPI.setUpTwoFactor(password));
    setStep('scan');
  });

  const handleTurnOn = submit(async () => {
    setRecoveryCodes(await authAPI.turnOnTwoFactor(password, setup!.secret, code));
    setStep('saveCodes');
    queryClient.invalidateQueries('me');
  });

  const handleTurnOff = submit(async () => {
    await authAPI.turnOffTwoFactor(password, code);
    await queryClient.invalidateQueries('me');
    close();
  });

  const passwordField = (
    <TextField
      id="two-factor-password"
      label="your password"
      type="password"
      autoComplete="current-password"
      autoFocus
      required
      value={password}
      onChange={(e) => setPassword(e.target.value)}
    />
  );
  const codeField = (label: string) => (
    <TextField
      id="two-factor-code"
      label={label}
      autoComplete="one-time-code"
      required
      value={code}
      onChange={(e) => setCode(e.target.value)}
    />
  );
  const cancel = (
    <Button variant="ghost" onClick={close} disabled={isBusy}>
      cancel
    </Button>
  );

  return (
    <Card>
      <CardHeader title="two-factor sign-in" />
      <div className="space-y-5 p-5">
        {error && <FormError>{error}</FormError>}

        {step === 'closed' && (
          <>
            <p className={me.two_factor ? '' : 'text-muted'}>
              {me.two_factor
                ? `On. Signing in takes your password and a code from your phone. Recovery codes left: ${me.recovery_codes_left}.`
                : 'Off. Turn it on to ask for a code from your phone as well as your password.'}
            </p>
            {me.two_factor ? (
              <Button onClick={() => setStep('turnOff')}>turn off…</Button>
            ) : (
              <Button variant="primary" onClick={() => setStep('password')}>
                turn on…
              </Button>
            )}
          </>
        )}

        {step === 'password' && (
          <form onSubmit={handlePassword} className="max-w-sm space-y-5">
            {passwordField}
            <div className="flex gap-3">
              <Button type="submit" variant="primary" disabled={isBusy}>
                continue
              </Button>
              {cancel}
            </div>
          </form>
        )}

        {step === 'scan' && setup && (
          <form onSubmit={handleTurnOn} className="space-y-5">
            <p>Scan this with an authenticator app, such as Google Authenticator or 1Password, then enter its code.</p>
            <img src={setup.qr} alt="QR code for your authenticator app" className="w-52 rounded-md" />
            <p className="text-sm text-muted">
              Can't scan it? Enter this key in the app:{' '}
              <code className="select-all break-all text-ink">{setup.secret}</code>
            </p>
            <div className="max-w-sm">{codeField('6-digit code')}</div>
            <div className="flex gap-3">
              <Button type="submit" variant="primary" disabled={isBusy}>
                turn on
              </Button>
              {cancel}
            </div>
          </form>
        )}

        {step === 'saveCodes' && (
          <>
            <p>
              Two-factor sign-in is on. <strong className="font-medium">Save these recovery codes now</strong>, somewhere
              other than your phone. Each one signs you in once if you lose it, and they won't be shown again.
            </p>
            <CopyField label="recovery codes" value={recoveryCodes.join('\n')} />
            <Button variant="primary" onClick={close}>
              I've saved them
            </Button>
          </>
        )}

        {step === 'turnOff' && (
          <form onSubmit={handleTurnOff} className="max-w-sm space-y-5">
            {passwordField}
            {codeField('6-digit code or recovery code')}
            <div className="flex gap-3">
              <Button type="submit" variant="danger" disabled={isBusy}>
                turn off
              </Button>
              {cancel}
            </div>
          </form>
        )}
      </div>
    </Card>
  );
};

export default TwoFactorCard;
