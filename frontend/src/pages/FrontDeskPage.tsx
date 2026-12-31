import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from 'react-query';
import { desksAPI, peopleAPI } from '../api/api';
import { becomeDesk } from '../api/desk';
import CopyField from '../components/common/CopyField';
import { Button, Card, CardHeader, ConfirmButton, EmptyState, ErrorState, PageHeader, SkeletonRows, TextField } from '../components/ui';
import { useToast } from '../context/ToastContext';
import { useRole } from '../hooks/useRole';
import { errorMessage } from '../lib/errors';
import { formatAgo } from '../lib/format';

const Desks = () => {
  const queryClient = useQueryClient();
  const showToast = useToast();
  const { data: desks, isError, refetch } = useQuery('desks', desksAPI.list);
  const [name, setName] = useState('');
  const refresh = () => queryClient.invalidateQueries('desks');
  const create = useMutation(() => desksAPI.create(name), {
    onSuccess: () => {
      setName('');
      refresh();
    },
  });
  const remove = useMutation((id: number) => desksAPI.remove(id), {
    onSuccess: (_, id) => {
      if (create.data?.id === id) create.reset();
      refresh();
    },
    onError: (err: any) => showToast(errorMessage(err, "Couldn't remove it. Please try again."), { error: true }),
  });
  const created = create.data;

  return (
    <Card className="mb-4">
      <CardHeader title="tablets" />
      <form
        onSubmit={(e) => {
          e.preventDefault();
          create.mutate();
        }}
        className="flex flex-wrap items-end gap-3 p-5"
      >
        <div className="min-w-0 flex-1 basis-56">
          <TextField
            id="desk-name"
            label="name for a new one"
            placeholder="by the door"
            required
            maxLength={100}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </div>
        <Button type="submit" variant="primary" disabled={create.isLoading}>
          set up a tablet
        </Button>
        {create.isError && (
          <p role="alert" className="w-full text-sm text-danger">
            {errorMessage(create.error, "Couldn't set it up. Please try again.")}
          </p>
        )}
      </form>
      {created && (
        <div className="space-y-4 px-5 pb-5">
          <div className="flex flex-wrap items-start gap-4">
            <img src={created.qr} alt="QR code for the tablet's link" className="h-44 w-44 rounded-md bg-white" />
            <div className="min-w-0 flex-1 basis-64">
              <CopyField
                label={`Scan this with the tablet, or open the link on it, to make it "${created.name}". It won't be shown again, and works for whoever has it, so don't share it.`}
                value={created.url}
              />
            </div>
          </div>
          <ConfirmButton
            variant="outline"
            confirmLabel="press again: this signs you out here"
            onConfirm={() => {
              becomeDesk(created.url.split('#')[1]);
              window.location.href = '/desk';
            }}
          >
            use this device instead
          </ConfirmButton>
        </div>
      )}
      {isError ? (
        <ErrorState what="your tablets" onRetry={() => refetch()} />
      ) : !desks ? (
        <SkeletonRows rows={1} />
      ) : (
        desks.length > 0 && (
          <ul className="divide-y border-t">
            {desks.map((desk) => (
              <li key={desk.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-5 py-3">
                <div className="min-w-0 flex-1 basis-48">
                  <p className="break-words font-medium">{desk.name}</p>
                  <p className="text-sm text-muted">
                    {desk.last_used_at ? `last used ${formatAgo(desk.last_used_at)}` : 'not opened yet'}
                  </p>
                </div>
                <ConfirmButton
                  confirmLabel="press again to turn it off"
                  onConfirm={() => remove.mutate(desk.id)}
                >
                  turn off
                </ConfirmButton>
              </li>
            ))}
          </ul>
        )
      )}
    </Card>
  );
};

const People = () => {
  const queryClient = useQueryClient();
  const showToast = useToast();
  const { data: people, isError, refetch } = useQuery('people', peopleAPI.list);
  const [name, setName] = useState('');
  const refresh = () => queryClient.invalidateQueries('people');
  const add = useMutation(() => peopleAPI.add(name), {
    onSuccess: () => {
      setName('');
      refresh();
    },
  });
  const remove = useMutation(peopleAPI.remove, {
    onSuccess: refresh,
    onError: (err: any) => showToast(errorMessage(err, "Couldn't remove them. Please try again."), { error: true }),
  });

  return (
    <Card>
      <CardHeader title="names" />
      <p className="max-w-prose px-5 pt-5 text-sm text-muted">
        People who borrow without an account. They can add themselves at the tablet. Members and borrowers with an
        account are on its list already.
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          add.mutate();
        }}
        className="flex flex-wrap items-end gap-3 p-5"
      >
        <div className="min-w-0 flex-1 basis-56">
          <TextField
            id="person-name"
            label="name"
            required
            maxLength={100}
            autoComplete="off"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </div>
        <Button type="submit" disabled={add.isLoading}>
          add
        </Button>
        {add.isError && (
          <p role="alert" className="w-full text-sm text-danger">
            {errorMessage(add.error, "Couldn't add them. Please try again.")}
          </p>
        )}
      </form>
      {isError ? (
        <ErrorState what="the names" onRetry={() => refetch()} />
      ) : !people ? (
        <SkeletonRows rows={2} />
      ) : people.length === 0 ? (
        <div className="border-t">
          <EmptyState title="Nobody yet" />
        </div>
      ) : (
        <ul className="divide-y border-t">
          {people.map((person) => (
            <li key={person.id} className="flex items-center justify-between gap-4 px-5 py-2">
              <span className="min-w-0 break-words">{person.name}</span>
              <ConfirmButton
                confirmLabel="press again to remove"
                onConfirm={() => remove.mutate(person.id)}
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

const FrontDeskPage = () => {
  const { isOwner } = useRole();
  return (
    <>
      <PageHeader
        title="front desk"
        description="A shared tablet where people scan a tool, pick their name and take it, or bring it back. Nobody signs in on it, and it can't do anything else."
      />
      {isOwner && <Desks />}
      <People />
    </>
  );
};

export default FrontDeskPage;
