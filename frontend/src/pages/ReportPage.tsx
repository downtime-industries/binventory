import { FormEvent, ReactNode, useState } from 'react';
import { useMutation, useQuery } from 'react-query';
import { Link } from 'react-router-dom';
import { reportAPI } from '../api/api';
import { Button, ButtonLink, Card, CardHeader, EmptyState, ErrorState, Field, PageHeader, Readouts, SkeletonRows, TextField } from '../components/ui';
import { useLocations } from '../hooks/useLocations';
import { FormError } from '../layouts/AuthLayout';
import { errorMessage } from '../lib/errors';
import { formatNumber, formatWholeMoney } from '../lib/format';
import { useOverlayLinks } from '../lib/links';
import { MARKETING_URL } from '../lib/marketing';
import type { ReportOptions, ReportSummary } from '../types';

const localDay = () => {
  const now = new Date();
  return [now.getFullYear(), now.getMonth() + 1, now.getDate()].map((n) => String(n).padStart(2, '0')).join('-');
};

const save = (pdf: Blob, name: string) => {
  const url = URL.createObjectURL(pdf);
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
  // Some browsers read the file after the click returns.
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
};

const ReportForm = ({ summary }: { summary: ReportSummary }) => {
  const [preparedFor, setPreparedFor] = useState('');
  const [address, setAddress] = useState('');
  const [policyNumber, setPolicyNumber] = useState('');
  const [locationId, setLocationId] = useState('');
  const [minCost, setMinCost] = useState('');
  const [photos, setPhotos] = useState(true);
  const { data: areas } = useLocations({ type: 'area' });

  const { mutate, isLoading, isSuccess, error } = useMutation<Blob, any, ReportOptions>(reportAPI.create);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    const today = localDay();
    mutate(
      {
        prepared_for: preparedFor.trim() || undefined,
        address: address.trim() || undefined,
        policy_number: policyNumber.trim() || undefined,
        location_id: Number(locationId) || undefined,
        min_cost: Number(minCost) || undefined,
        photos,
        today,
      },
      { onSuccess: (pdf) => save(pdf, `home-inventory-${today}.pdf`) }
    );
  };

  return (
    <form onSubmit={handleSubmit}>
      <div className="grid gap-5 p-5 sm:grid-cols-2">
        <TextField
          id="report-name"
          label="your name (optional)"
          autoComplete="name"
          maxLength={200}
          value={preparedFor}
          onChange={(e) => setPreparedFor(e.target.value)}
        />
        <TextField
          id="report-policy"
          label="policy number (optional)"
          autoComplete="off"
          maxLength={100}
          value={policyNumber}
          onChange={(e) => setPolicyNumber(e.target.value)}
        />
        <div className="sm:col-span-2">
          <TextField
            id="report-address"
            label="address (optional)"
            autoComplete="street-address"
            maxLength={300}
            hint="Your name, policy number and address are printed at the top. We don't keep them."
            value={address}
            onChange={(e) => setAddress(e.target.value)}
          />
        </div>
        <Field id="report-place" label="what to include">
          <select id="report-place" className="input" value={locationId} onChange={(e) => setLocationId(e.target.value)}>
            <option value="">everything</option>
            {areas?.map((area) => (
              <option key={area.id} value={area.id}>
                {area.name}
              </option>
            ))}
          </select>
        </Field>
        <TextField
          id="report-min"
          label="leave out items that cost less than ($)"
          type="number"
          inputMode="decimal"
          min="0"
          step="0.01"
          placeholder="0.00"
          value={minCost}
          onChange={(e) => setMinCost(e.target.value)}
        />
        <div className="sm:col-span-2">
          <label className="flex min-h-[32px] items-center gap-3">
            <input
              type="checkbox"
              className="h-4 w-4 flex-none"
              checked={photos && summary.photos_included}
              disabled={!summary.photos_included}
              onChange={(e) => setPhotos(e.target.checked)}
            />
            include photos
          </label>
          {!summary.photos_included && (
            <p className="mt-1.5 text-label text-muted">
              Photos in the report come with a paid plan.
              {MARKETING_URL && (
                <>
                  {' '}
                  <Link to="/billing" className="link">
                    See plans
                  </Link>
                </>
              )}
            </p>
          )}
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-4 border-t p-5">
        <Button type="submit" variant="primary" disabled={isLoading}>
          {isLoading ? 'making it…' : 'download PDF'}
        </Button>
        <p role="status" className="text-sm text-muted">
          {isLoading
            ? 'A big inventory with photos can take a minute.'
            : isSuccess && "Downloaded. Keep a copy somewhere that isn't your home."}
        </p>
      </div>
      {error && !isLoading && (
        <div className="px-5 pb-5">
          <FormError>{errorMessage(error, "Couldn't make the report. Please try again.")}</FormError>
        </div>
      )}
    </form>
  );
};

const ReportPage = () => {
  const { data: summary, isError, refetch } = useQuery('report', reportAPI.getSummary, { refetchOnMount: 'always' });
  const { newItemLink } = useOverlayLinks();

  let body: ReactNode;
  if (isError) {
    body = <Card><ErrorState what="your report" onRetry={() => refetch()} /></Card>;
  } else if (!summary) {
    body = <Card><SkeletonRows /></Card>;
  } else if (summary.item_count === 0) {
    body = (
      <Card>
        <EmptyState
          title="Nothing to report yet"
          action={
            <ButtonLink to={newItemLink()} variant="primary">
              add item
            </ButtonLink>
          }
        >
          Add the things you'd want to claim for, starting with the expensive ones.
        </EmptyState>
      </Card>
    );
  } else {
    body = (
      <div className="space-y-4">
        <Readouts
          tone="green"
          size="sm"
          readouts={[
            { label: 'total cost', value: formatWholeMoney(summary.total_cost), hint: `${formatNumber(summary.item_count)} items` },
            { label: 'without a cost', value: formatNumber(summary.without_cost), hint: 'left out of the total' },
            { label: 'without a photo', value: formatNumber(summary.without_photo) },
            {
              label: 'without a serial number',
              value: formatNumber(summary.without_serial_number),
              hint: 'matters for electronics and appliances',
            },
          ]}
        />
        <Card>
          <CardHeader title="make the report" />
          <ReportForm summary={summary} />
        </Card>
      </div>
    );
  }

  return (
    <>
      <PageHeader
        title="insurance report"
        description="A PDF of what you own, room by room, with what each thing cost, its serial number and when you bought it. Ask your insurer what else it needs."
      />
      {body}
    </>
  );
};

export default ReportPage;
