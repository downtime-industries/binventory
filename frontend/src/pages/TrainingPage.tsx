import { useState } from 'react';
import { useQuery } from 'react-query';
import { trainingsAPI } from '../api/api';
import {
  Button,
  Card,
  CardHeader,
  ConfirmButton,
  EmptyState,
  ErrorState,
  Field,
  PageHeader,
  SkeletonRows,
  TextField,
} from '../components/ui';
import { useToast } from '../context/ToastContext';
import { useTrainingChange, useTrainings } from '../hooks/useTrainings';
import { errorMessage } from '../lib/errors';
import { formatDateTime, plural } from '../lib/format';
import type { Training } from '../types';

const NameForm = ({
  id,
  label,
  button,
  start = '',
  placeholder,
  save,
  onCancel,
}: {
  id: string;
  label: string;
  button: string;
  start?: string;
  placeholder?: string;
  save: (name: string) => Promise<unknown>;
  onCancel?: () => void;
}) => {
  const [name, setName] = useState(start);
  const change = useTrainingChange(save);
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        change.mutate(name.trim(), { onSuccess: () => (onCancel ? onCancel() : setName('')) });
      }}
      className="flex flex-wrap items-end gap-3 p-5"
    >
      <div className="min-w-0 flex-1 basis-56">
        <TextField
          id={id}
          label={label}
          placeholder={placeholder}
          required
          maxLength={100}
          autoComplete="off"
          autoFocus={!!onCancel}
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
      </div>
      <Button type="submit" variant="primary" disabled={change.isLoading || !name.trim()}>
        {button}
      </Button>
      {onCancel && <Button onClick={onCancel}>never mind</Button>}
      {change.isError && (
        <p role="alert" className="w-full text-sm text-danger">
          {errorMessage(change.error, "Couldn't save it. Please try again.")}
        </p>
      )}
    </form>
  );
};

const TrainingCard = ({ training }: { training: Training }) => {
  const showToast = useToast();
  const [isRenaming, setIsRenaming] = useState(false);
  const { data: everyone } = useQuery('training-people', trainingsAPI.people, { staleTime: 0 });
  const mark = useTrainingChange((key: string) => trainingsAPI.mark(training.id, key));
  const unmark = useTrainingChange((key: string) => trainingsAPI.unmark(training.id, key));
  const remove = useTrainingChange(() => trainingsAPI.remove(training.id));
  const failed = { onError: (err: any) => showToast(errorMessage(err, "That didn't work. Please try again."), { error: true }) };

  const trained = new Set(training.people.map((person) => person.key));
  const others = everyone?.filter((person) => !trained.has(person.key)) ?? [];
  const items = training.item_count;

  return (
    <Card>
      <CardHeader title={training.name} />
      {isRenaming ? (
        <NameForm
          id={`rename-${training.id}`}
          label="name"
          button="save"
          start={training.name}
          save={(name) => trainingsAPI.rename(training.id, name)}
          onCancel={() => setIsRenaming(false)}
        />
      ) : (
        <div className="flex flex-wrap items-center gap-2 px-5 pt-4">
          <p className="mr-auto text-sm text-muted">
            {items ? `${plural(items, 'item')} ${items === 1 ? 'needs' : 'need'} it` : 'No items need it yet'}
          </p>
          <Button variant="ghost" onClick={() => setIsRenaming(true)}>
            rename
          </Button>
          <ConfirmButton
            confirmLabel={items ? `press again: anyone can then take ${items === 1 ? 'that item' : `those ${items} items`}` : 'press again to delete'}
            disabled={remove.isLoading}
            onConfirm={() => remove.mutate(undefined, failed)}
          >
            delete
          </ConfirmButton>
        </div>
      )}

      <div className="p-5">
        <Field id={`train-${training.id}`} label="mark someone as trained">
          <select
            id={`train-${training.id}`}
            className="input"
            value=""
            disabled={mark.isLoading || !others.length}
            onChange={(e) => e.target.value && mark.mutate(e.target.value, failed)}
          >
            <option value="">{others.length ? 'choose a person' : 'everyone here is trained'}</option>
            {others.map((person) => (
              <option key={person.key} value={person.key}>
                {person.name}
              </option>
            ))}
          </select>
        </Field>
      </div>

      {training.people.length === 0 ? (
        <p className="border-t px-5 py-4 text-sm text-muted">Nobody is trained yet.</p>
      ) : (
        <ul className="divide-y border-t">
          {training.people.map((person) => (
            <li key={person.key} className="flex items-center justify-between gap-4 px-5 py-2">
              <div className="min-w-0">
                <p className="break-words">{person.name}</p>
                <p className="text-sm text-muted">since {formatDateTime(person.trained_at)}</p>
              </div>
              <ConfirmButton
                confirmLabel="press again to remove"
                aria-label={`Remove ${person.name} from ${training.name}`}
                disabled={unmark.isLoading}
                onConfirm={() => unmark.mutate(person.key, failed)}
              >
                remove
              </ConfirmButton>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
};

const TrainingPage = () => {
  const { data: trainings, isError, refetch } = useTrainings();
  return (
    <>
      <PageHeader
        title="training"
        description="Some items need training. Only people marked as trained here can take them, and that goes for you too."
      />
      <Card className="mb-4">
        <NameForm id="new-training" label="add a training" placeholder="laser cutter" button="add" save={trainingsAPI.create} />
      </Card>
      {isError ? (
        <Card>
          <ErrorState what="the trainings" onRetry={() => refetch()} />
        </Card>
      ) : !trainings ? (
        <Card>
          <SkeletonRows />
        </Card>
      ) : trainings.length === 0 ? (
        <Card>
          <EmptyState title="No trainings yet">
            Add one here, then edit an item to say that it needs it. Items without one can be taken by anyone.
          </EmptyState>
        </Card>
      ) : (
        <div className="grid items-start gap-4 lg:grid-cols-2">
          {trainings.map((training) => (
            <TrainingCard key={training.id} training={training} />
          ))}
        </div>
      )}
    </>
  );
};

export default TrainingPage;
