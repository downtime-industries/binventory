import { FormEvent, ReactNode, useEffect, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from 'react-query';
import { useSearchParams } from 'react-router-dom';
import { ArrowLeftIcon, MinusIcon, PlusIcon } from '@heroicons/react/24/outline';
import { becomeDesk, deskAPI, forgetDeskToken, getDeskToken } from '../api/desk';
import Logo from '../components/common/Logo';
import Scanner from '../components/desk/Scanner';
import { Button, Card, ErrorState, IconButton, SkeletonRows, TextField } from '../components/ui';
import AuthLayout from '../layouts/AuthLayout';
import { errorMessage } from '../lib/errors';
import { formatDay, formatNumber } from '../lib/format';
import { readLabel } from '../lib/labels';
import { dueLabel, isOverdue } from '../lib/loans';
import type { DeskItem, DeskLoan, DeskPerson } from '../types';

// Whoever comes next starts from the beginning.
const IDLE_MS = 60_000;
const DONE_MS = 7_000;
// Enough names to want a search.
const MANY_NAMES = 12;

type Step =
  | { at: 'start'; notice?: string }
  | { at: 'scan'; notice?: string }
  | { at: 'item'; id: number }
  | { at: 'who'; item: DeskItem; quantity: number }
  | { at: 'done'; title: string; note?: string };

// Big enough to press on a tablet across a counter.
const BIG = '!min-h-[60px] !px-7 !text-title';

const some = (quantity: number, name: string) => (quantity > 1 ? `${formatNumber(quantity)} × ${name}` : name);

const HowMany = ({ value, max, onChange }: { value: number; max: number; onChange: (value: number) => void }) => (
  <div role="group" aria-label="How many" className="flex items-center gap-2">
    <IconButton
      label="One fewer"
      icon={MinusIcon}
      className="!h-[60px] !w-[60px] border border-control"
      disabled={value <= 1}
      onClick={() => onChange(value - 1)}
    />
    <output className="min-w-[3.5rem] text-center text-figure">{formatNumber(value)}</output>
    <IconButton
      label="One more"
      icon={PlusIcon}
      className="!h-[60px] !w-[60px] border border-control"
      disabled={value >= max}
      onClick={() => onChange(value + 1)}
    />
  </div>
);

const Problem = ({ children }: { children: ReactNode }) => (
  <p role="alert" className="text-danger">
    {children}
  </p>
);

const LoanRow = ({ item, loan, onDone }: { item: DeskItem; loan: DeskLoan; onDone: (step: Step) => void }) => {
  const queryClient = useQueryClient();
  const [quantity, setQuantity] = useState(loan.quantity);
  const giveBack = useMutation<DeskItem, any, void>(() => deskAPI.checkIn(item.id, loan.id, quantity), {
    onSuccess: () =>
      onDone({
        at: 'done',
        title: `${some(quantity, item.name)} ${quantity > 1 ? 'are' : 'is'} back`,
        note: item.place && `Please put ${quantity > 1 ? 'them' : 'it'} in ${item.place}.`,
      }),
    onError: () => queryClient.invalidateQueries(['desk-item', item.id]),
  });
  const due = dueLabel(loan);

  return (
    <li className="flex flex-wrap items-center justify-between gap-4 px-5 py-4">
      <div className="min-w-0 flex-1 basis-56">
        <p className="break-words text-title">
          {item.quantity > 1 && `${formatNumber(loan.quantity)} `}
          {loan.borrower_name ? `with ${loan.borrower_name}` : 'checked out'}
        </p>
        {due && <p className={isOverdue(loan) ? 'text-danger' : 'text-muted'}>{due}</p>}
        {giveBack.isError && <Problem>{errorMessage(giveBack.error, "Couldn't return it. Please try again.")}</Problem>}
      </div>
      {loan.quantity > 1 && <HowMany value={quantity} max={loan.quantity} onChange={setQuantity} />}
      <Button
        className={BIG}
        variant={item.available ? 'outline' : 'primary'}
        disabled={giveBack.isLoading}
        aria-label={`Return ${some(quantity, item.name)}${loan.borrower_name ? ` from ${loan.borrower_name}` : ''}`}
        onClick={() => giveBack.mutate()}
      >
        return
      </Button>
    </li>
  );
};

const ItemStep = ({ id, go }: { id: number; go: (step: Step) => void }) => {
  const { data: item, error, refetch } = useQuery(['desk-item', id], () => deskAPI.item(id), { cacheTime: 0 });
  const [quantity, setQuantity] = useState(1);

  if (error) {
    const missing = [404, 422].includes((error as any)?.response?.status);
    return (
      <Card>
        {missing ? (
          <p className="px-5 py-8 text-title">That label is for something that isn't in this inventory any more.</p>
        ) : (
          <ErrorState what="it" onRetry={() => refetch()} />
        )}
      </Card>
    );
  }
  if (!item) return <Card><SkeletonRows rows={2} /></Card>;
  const taking = Math.min(quantity, item.available);

  return (
    <>
      <h1 className="break-words text-page font-light">{item.name}</h1>
      <p className="mt-2 text-title text-muted">
        {item.place || 'no place set'}
        {item.quantity > 1 && `, ${formatNumber(item.available)} of ${formatNumber(item.quantity)} here`}
      </p>
      {item.training && <p className="mt-2 break-words text-title">Only for people trained for {item.training}.</p>}

      {item.available > 0 && (
        <div className="mt-8 flex flex-wrap items-center gap-4">
          {item.available > 1 && <HowMany value={taking} max={item.available} onChange={setQuantity} />}
          <Button className={BIG} variant="primary" onClick={() => go({ at: 'who', item, quantity: taking })}>
            take {item.available > 1 ? formatNumber(taking) : 'it'}
          </Button>
        </div>
      )}
      {!item.available && !item.loans.length && <p className="mt-8 text-title">There are none left.</p>}

      {item.loans.length > 0 && (
        <Card tone="green" className="mt-8">
          <ul className="divide-y">
            {item.loans.map((loan) => (
              <LoanRow key={`${loan.id}-${loan.quantity}`} item={item} loan={loan} onDone={go} />
            ))}
          </ul>
        </Card>
      )}
    </>
  );
};

const WhoStep = ({ item, quantity, go }: { item: DeskItem; quantity: number; go: (step: Step) => void }) => {
  const { data: people, isError, refetch } = useQuery('desk-people', deskAPI.people, { staleTime: 0 });
  const [filter, setFilter] = useState('');
  const [newName, setNewName] = useState<string | null>(null);

  const take = useMutation<{ person: DeskPerson; after: DeskItem }, any, DeskPerson | string>(
    async (who) => {
      const person = typeof who === 'string' ? await deskAPI.addPerson(who) : who;
      // From here they're on the list, so trying again doesn't add them twice.
      if (typeof who === 'string') {
        setNewName(null);
        refetch();
      }
      return { person, after: await deskAPI.checkOut(item.id, person.key, quantity) };
    },
    {
      onSuccess: ({ person, after }) => {
        // The newest loan is theirs.
        const due = after.loans[after.loans.length - 1]?.due_on;
        go({
          at: 'done',
          title: `${some(quantity, item.name)} ${quantity > 1 ? 'are' : 'is'} yours, ${person.name}`,
          note: due ? `Please bring ${quantity > 1 ? 'them' : 'it'} back by ${formatDay(due)}.` : undefined,
        });
      },
    }
  );

  const words = filter.trim().toLowerCase();
  const shown = people?.filter((person) => person.name.toLowerCase().includes(words));

  return (
    <>
      <h1 className="text-page font-light">Who are you?</h1>
      <p className="mt-2 break-words text-title text-muted">Taking {some(quantity, item.name)}</p>
      {take.isError && (
        <div className="mt-4">
          <Problem>{errorMessage(take.error, "Couldn't check it out. Please try again.")}</Problem>
        </div>
      )}

      {newName !== null ? (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            take.mutate(newName.trim());
          }}
          className="mt-8 max-w-md"
        >
          <TextField
            id="new-name"
            label="your name"
            required
            autoFocus
            autoComplete="off"
            maxLength={100}
            hint="It goes on the list, so next time you can just pick it."
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
          />
          <div className="mt-6 flex flex-wrap gap-3">
            <Button type="submit" variant="primary" className={BIG} disabled={take.isLoading || !newName.trim()}>
              {take.isLoading ? 'checking out…' : 'take it'}
            </Button>
            <Button className={BIG} onClick={() => setNewName(null)}>
              back to the names
            </Button>
          </div>
        </form>
      ) : isError ? (
        <Card className="mt-8">
          <ErrorState what="the names" onRetry={() => refetch()} />
        </Card>
      ) : !people || !shown ? (
        <Card className="mt-8">
          <SkeletonRows />
        </Card>
      ) : (
        <>
          {people.length > MANY_NAMES && (
            <div className="mt-8 max-w-md">
              <TextField
                id="find-name"
                label="find your name"
                type="search"
                autoComplete="off"
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
              />
            </div>
          )}
          <ul className="mt-8 grid grid-cols-2 gap-3 md:grid-cols-3">
            {shown.map((person) => (
              <li key={person.key}>
                <Button
                  className={`${BIG} w-full !justify-start !whitespace-normal break-words text-left`}
                  disabled={take.isLoading}
                  onClick={() => take.mutate(person)}
                >
                  <span className="min-w-0 break-words">{person.name}</span>
                </Button>
              </li>
            ))}
          </ul>
          {!shown.length && <p className="text-muted">Nobody by that name yet.</p>}
          {item.training ? (
            // Someone new can't have been marked as trained yet.
            <p className="mt-6 text-muted">
              Not on the list? The people who run this have to add you, and mark you as trained for {item.training}.
            </p>
          ) : (
            <Button
              className={`${BIG} mt-6`}
              variant="ghost"
              disabled={take.isLoading}
              onClick={() => setNewName(filter.trim())}
            >
              I'm not on the list
            </Button>
          )}
        </>
      )}
    </>
  );
};

const Search = ({ onLabel, onPick }: { onLabel: (text: string) => boolean; onPick: (id: number) => void }) => {
  const [text, setText] = useState('');
  const [wanted, setWanted] = useState('');
  useEffect(() => {
    const timer = setTimeout(() => setWanted(readLabel(text) ? '' : text.trim()), 250);
    return () => clearTimeout(timer);
  }, [text]);
  const { data, isError, refetch } = useQuery(['desk-search', wanted], () => deskAPI.search(wanted), {
    enabled: !!wanted,
    keepPreviousData: true,
    cacheTime: 0,
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    // A handheld scanner types into whatever has the cursor.
    if (onLabel(text)) setText('');
    else setWanted(text.trim());
  };

  return (
    <div>
      <form onSubmit={submit}>
        <TextField
          id="desk-search"
          label="or find it by name"
          type="search"
          autoComplete="off"
          maxLength={200}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
      </form>
      {wanted && isError && (
        <Card className="mt-3">
          <ErrorState what="the items" onRetry={() => refetch()} />
        </Card>
      )}
      {wanted && !isError && data && (
        <Card tone="green" className="mt-3">
          {data.length === 0 && <p className="px-5 py-4 text-muted">Nothing by that name.</p>}
          <ul className="divide-y">
            {data.map((item) => (
              <li key={item.id}>
                <button
                  type="button"
                  onClick={() => onPick(item.id)}
                  className="flex min-h-[60px] w-full items-center justify-between gap-4 px-5 py-3 text-left hover:bg-raised"
                >
                  <span className="min-w-0">
                    <span className="block break-words text-title">{item.name}</span>
                    <span className="block break-words text-sm text-muted">{item.place}</span>
                  </span>
                  {!item.available && item.loans.length > 0 && <span className="flex-none text-green-ink">out</span>}
                </button>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
};

const Desk = () => {
  const [params, setParams] = useSearchParams();
  const [step, setStep] = useState<Step>(() => {
    // From a label scanned with the tablet's own camera app.
    const id = Number(params.get('item'));
    return id ? { at: 'item', id } : { at: 'start' };
  });
  const { data: info, error } = useQuery('desk', deskAPI.info, { refetchInterval: 10 * 60_000 });
  const queryClient = useQueryClient();

  const go = (next: Step) => {
    if (params.has('item')) setParams({}, { replace: true });
    // A search and a set of names shouldn't outlast whoever they were for.
    if (next.at === 'start') queryClient.removeQueries('desk-search');
    setStep(next);
    window.scrollTo(0, 0);
  };
  const latest = useRef(go);
  latest.current = go;

  // True if it was one of our labels.
  const readText = (text: string) => {
    const label = readLabel(text);
    if (!label) return false;
    if (label.kind === 'item') go({ at: 'item', id: label.id });
    else {
      const notice = 'That label is for a place. Scan the one on the tool itself.';
      go(step.at === 'scan' ? { at: 'scan', notice } : { at: 'start', notice });
    }
    return true;
  };
  const read = useRef(readText);
  read.current = readText;

  useEffect(() => {
    if (step.at === 'start') return;
    let timer: ReturnType<typeof setTimeout>;
    const restart = () => {
      clearTimeout(timer);
      timer = setTimeout(() => latest.current({ at: 'start' }), step.at === 'done' ? DONE_MS : IDLE_MS);
    };
    restart();
    window.addEventListener('pointerdown', restart);
    window.addEventListener('keydown', restart);
    return () => {
      clearTimeout(timer);
      window.removeEventListener('pointerdown', restart);
      window.removeEventListener('keydown', restart);
    };
  }, [step]);

  // A handheld scanner acts as a keyboard: it types the label, then Enter.
  useEffect(() => {
    let typed = '';
    let last = 0;
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement) return;
      if (e.timeStamp - last > 500) typed = '';
      last = e.timeStamp;
      if (e.key === 'Enter') {
        // Or it would also press whichever button was used last.
        if (read.current(typed)) e.preventDefault();
        typed = '';
      } else if (e.key.length === 1) typed += e.key;
    };
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  }, []);

  if ((error as any)?.response?.status === 401) {
    return (
      <AuthLayout title="This front desk is turned off">
        <p className="mb-6 text-muted">An owner can set it up again from the front desk page.</p>
        <Button
          onClick={() => {
            forgetDeskToken();
            window.location.href = '/login';
          }}
        >
          sign in
        </Button>
      </AuthLayout>
    );
  }

  return (
    <div className="min-h-screen">
      <header className="flex min-h-[72px] items-center justify-between gap-4 border-b px-5 sm:px-8">
        <Logo />
        {step.at === 'start' ? (
          <p className="min-w-0 truncate text-muted">{info?.workspace_name ?? info?.name}</p>
        ) : (
          <Button icon={ArrowLeftIcon} className="!min-h-[48px]" onClick={() => go({ at: 'start' })}>
            start over
          </Button>
        )}
      </header>
      <main className="mx-auto w-full max-w-3xl px-5 py-10 sm:px-8">
        {'notice' in step && step.notice && (
          <p role="status" className="mb-6 rounded-lg border border-blue-ink px-5 py-4">
            {step.notice}
          </p>
        )}
        {step.at === 'start' && (
          <>
            <h1 className="text-page font-light">Taking something, or bringing it back?</h1>
            <Button
              variant="primary"
              className="mb-10 mt-8 !min-h-[120px] w-full !text-figure"
              onClick={() => go({ at: 'scan' })}
            >
              scan its label
            </Button>
            <Search onLabel={readText} onPick={(id) => go({ at: 'item', id })} />
          </>
        )}
        {step.at === 'scan' && (
          <>
            <h1 className="mb-6 text-page font-light">Hold the label up to the camera</h1>
            <Scanner onRead={readText} />
          </>
        )}
        {step.at === 'item' && <ItemStep key={step.id} id={step.id} go={go} />}
        {step.at === 'who' && <WhoStep item={step.item} quantity={step.quantity} go={go} />}
        {step.at === 'done' && (
          <div role="status" className="py-10">
            <p className="break-words text-page font-light">{step.title}</p>
            {step.note && <p className="mt-4 break-words text-title text-muted">{step.note}</p>}
            <Button variant="primary" className={`${BIG} mt-10`} onClick={() => go({ at: 'start' })}>
              done
            </Button>
          </div>
        )}
      </main>
    </div>
  );
};

// The set-up link carries the tablet's token after the #.
const tokenInLink = () => /^#(bvdesk_[\w-]{20,100})$/.exec(window.location.hash)?.[1];

const DeskPage = () => {
  const [offered, setOffered] = useState(() => {
    const token = tokenInLink();
    // Nobody to sign out, so there's nothing to ask.
    if (token && !localStorage.getItem('token')) becomeDesk(token);
    return token;
  });
  const isSignedIn = !!localStorage.getItem('token');

  useEffect(() => {
    // Off the screen and out of the address bar.
    if (window.location.hash) window.history.replaceState(null, '', window.location.pathname);
  }, []);

  if (offered && isSignedIn) {
    return (
      <AuthLayout title="Make this the front desk?">
        <p className="mb-6 text-muted">
          You'll be signed out in this browser. Anyone using it can then borrow and return things, and nothing else.
        </p>
        <Button
          variant="primary"
          onClick={() => {
            becomeDesk(offered);
            setOffered(undefined);
          }}
        >
          sign out and start
        </Button>
      </AuthLayout>
    );
  }
  if (!getDeskToken()) {
    return (
      <AuthLayout title="This isn't a front desk yet">
        <p className="text-muted">An owner can set one up from the front desk page, then open its link here.</p>
      </AuthLayout>
    );
  }
  return <Desk />;
};

export default DeskPage;
