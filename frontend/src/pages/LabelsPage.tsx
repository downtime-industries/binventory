import { FormEvent, ReactNode, useMemo, useState } from 'react';
import { useMutation, useQuery } from 'react-query';
import { useSearchParams } from 'react-router-dom';
import { labelsAPI } from '../api/api';
import { Button, Card, CardHeader, EmptyState, ErrorState, Field, PageHeader, SkeletonRows, TextField } from '../components/ui';
import { useLocations } from '../hooks/useLocations';
import { FormError } from '../layouts/AuthLayout';
import { downloadFile } from '../lib/download';
import { errorMessage } from '../lib/errors';
import { plural } from '../lib/format';
import type { LabelOptions, LabelSettings, LocationSummary } from '../types';

const MAX_LABELS = 1000;

interface Row {
  place: LocationSummary;
  depth: number;
}

// Each place followed by what's inside it, with "Bin 2" before "Bin 10".
// Labels print in this order too.
const inOrder = (places: LocationSummary[]): Row[] => {
  const inside = new Map<number | null, LocationSummary[]>();
  for (const place of places) inside.set(place.parent_id, [...(inside.get(place.parent_id) ?? []), place]);
  const rows: Row[] = [];
  const add = (parent: number | null, depth: number) => {
    const here = inside.get(parent) ?? [];
    here.sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
    for (const place of here) {
      rows.push({ place, depth });
      add(place.id, depth + 1);
    }
  };
  add(null, 0);
  return rows;
};

const withEverythingInside = (rows: Row[], id: number) => {
  const start = rows.findIndex((row) => row.place.id === id);
  if (start < 0) return [];
  const end = rows.findIndex((row, i) => i > start && row.depth <= rows[start].depth);
  return rows.slice(start, end < 0 ? undefined : end);
};

const ids = (rows: Row[]) => new Set(rows.map((row) => row.place.id));

const INDENT = ['', 'pl-7', 'pl-14'];

const LabelsForm = ({ rows, settings, startWith }: { rows: Row[]; settings: LabelSettings; startWith?: number }) => {
  // Rooms rarely want a sticker, so by default it's what's in them.
  const storage = rows.filter((row) => row.place.type !== 'area');
  const [chosen, setChosen] = useState(() => {
    const asked = startWith ? withEverythingInside(rows, startWith) : [];
    return ids(asked.length ? asked : storage);
  });
  const [sheetId, setSheetId] = useState('avery-5163');
  const [used, setUsed] = useState('');
  const [outlines, setOutlines] = useState(false);
  const { mutate, isLoading, isSuccess, error, reset } = useMutation<Blob, any, LabelOptions>(labelsAPI.create);

  const sheet = settings.sheets.find((s) => s.id === sheetId) ?? settings.sheets[0];
  const skip = Math.min(Math.max(Math.trunc(Number(used)) || 0, 0), sheet.per_sheet - 1);
  const wanted = rows.filter((row) => chosen.has(row.place.id)).map((row) => row.place.id);
  const sheets = Math.ceil((wanted.length + skip) / sheet.per_sheet);
  const tooMany = wanted.length > MAX_LABELS;

  const choose = (next: Set<number>) => {
    reset();
    setChosen(next);
  };
  const toggle = (id: number) => {
    const next = new Set(chosen);
    if (!next.delete(id)) next.add(id);
    choose(next);
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    mutate(
      { location_ids: wanted, sheet: sheet.id, skip, outlines },
      { onSuccess: (pdf) => downloadFile(pdf, 'binventory-labels.pdf') }
    );
  };

  return (
    <form onSubmit={handleSubmit} className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <Card tone="blue">
        <CardHeader title="places" />
        <div className="flex flex-wrap gap-2 border-b px-3 py-2">
          <Button variant="ghost" onClick={() => choose(ids(storage))}>
            containers and bins
          </Button>
          <Button variant="ghost" onClick={() => choose(ids(rows))}>
            all
          </Button>
          <Button variant="ghost" onClick={() => choose(new Set())}>
            none
          </Button>
        </div>
        <ul className="max-h-[60vh] overflow-y-auto px-5 py-2">
          {rows.map(({ place, depth }) => (
            <li key={place.id} className={INDENT[depth]}>
              <label className="flex min-h-[40px] cursor-pointer items-center gap-3">
                <input
                  type="checkbox"
                  className="h-4 w-4 flex-none"
                  checked={chosen.has(place.id)}
                  onChange={() => toggle(place.id)}
                />
                <span className="min-w-0 break-words">{place.name}</span>
              </label>
            </li>
          ))}
        </ul>
      </Card>

      <Card>
        <CardHeader title="print" />
        <div className="space-y-5 p-5">
          <Field id="label-sheet" label="label size">
            <select
              id="label-sheet"
              className="input"
              value={sheet.id}
              onChange={(e) => {
                reset();
                setSheetId(e.target.value);
              }}
            >
              {settings.sheets.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
          </Field>
          <TextField
            id="label-used"
            label="labels already used on the first sheet"
            type="number"
            inputMode="numeric"
            min="0"
            max={sheet.per_sheet - 1}
            step="1"
            placeholder="0"
            value={used}
            onChange={(e) => {
              reset();
              setUsed(e.target.value);
            }}
          />
          <label className="flex min-h-[32px] items-center gap-3">
            <input
              type="checkbox"
              className="h-4 w-4 flex-none"
              checked={outlines}
              onChange={(e) => {
                reset();
                setOutlines(e.target.checked);
              }}
            />
            draw lines to cut along, for plain paper
          </label>
          <p className="text-sm text-muted">
            Print at actual size (100%), not "fit to page", so labels line up with the stickers.
          </p>
          {!settings.opens_on_phones && (
            <p role="alert" className="rounded border border-danger px-3 py-2 text-sm">
              These labels would lead to {settings.address}, which a phone can't open. Set FRONTEND_URL on your server to
              an address your phone can reach before you print.
            </p>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-4 border-t p-5">
          <Button type="submit" variant="primary" disabled={isLoading || !wanted.length || tooMany}>
            {isLoading ? 'making them…' : 'download PDF'}
          </Button>
          <p role="status" className="text-sm text-muted">
            {tooMany
              ? `That's ${wanted.length.toLocaleString()} labels. Choose up to ${MAX_LABELS.toLocaleString()} at a time.`
              : isSuccess
                ? 'Downloaded. Scan one with your phone before you stick them all on.'
                : wanted.length
                  ? `${plural(wanted.length, 'label')} on ${plural(sheets, 'sheet')}`
                  : 'Choose at least one place.'}
          </p>
        </div>
        {error && !isLoading && (
          <div className="px-5 pb-5">
            <FormError>{errorMessage(error, "Couldn't make the labels. Please try again.")}</FormError>
          </div>
        )}
      </Card>
    </form>
  );
};

const LabelsPage = () => {
  const [params] = useSearchParams();
  const places = useLocations();
  const settings = useQuery('label-settings', labelsAPI.getSettings);
  const rows = useMemo(() => places.data && inOrder(places.data), [places.data]);

  let body: ReactNode;
  if (places.isError || settings.isError) {
    body = (
      <Card>
        <ErrorState
          what="your places"
          onRetry={() => {
            places.refetch();
            settings.refetch();
          }}
        />
      </Card>
    );
  } else if (!rows || !settings.data) {
    body = <Card><SkeletonRows /></Card>;
  } else if (rows.length === 0) {
    body = (
      <Card>
        <EmptyState title="No places to label yet">
          Give an item an area, container or bin, and you can print a label for it here.
        </EmptyState>
      </Card>
    );
  } else {
    body = <LabelsForm rows={rows} settings={settings.data} startWith={Number(params.get('for')) || undefined} />;
  }

  return (
    <>
      <PageHeader
        title="QR labels"
        crumbs={[{ label: 'places', to: '/locations' }]}
        description="Stick one on a bin or shelf. Scanning it with a phone shows what's inside, to anyone signed in to this inventory. A label keeps working if you rename or move the place."
      />
      {body}
    </>
  );
};

export default LabelsPage;
