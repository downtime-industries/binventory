import { useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { PencilIcon } from '@heroicons/react/24/outline';
import { useItem, useDeleteItem, useCheckOutItem } from '../../hooks/useItems';
import { useRole } from '../../hooks/useRole';
import { useToast } from '../../context/ToastContext';
import { errorMessage } from '../../lib/errors';
import { formatDateTime, formatDay, formatMoney, formatNumber } from '../../lib/format';
import { useOverlayLinks } from '../../lib/links';
import AuthenticatedImage from '../common/AuthenticatedImage';
import { OutPictogram } from '../common/Pictograms';
import PlacePath from '../common/PlacePath';
import TagBadge from '../common/TagBadge';
import { Button, ConfirmButton, ErrorState, Modal, Readouts, SkeletonRows } from '../ui';
import { LendForm, TakeForm } from './CheckOutForm';
import LoanHistory from './LoanHistory';
import LoansPanel from './LoansPanel';
import ItemForm from './ItemForm';

const Fact = ({ label, children }: { label: string; children: React.ReactNode }) => (
  <div className="min-w-0">
    <dt className="text-label text-muted">{label}</dt>
    <dd className="mt-1 break-words">{children}</dd>
  </div>
);

// Opens over any page via ?item=<id>
const ItemDetailModal = () => {
  const [params] = useSearchParams();
  const itemId = Number(params.get('item')) || 0;
  const navigate = useNavigate();
  const showToast = useToast();
  const { closeLink } = useOverlayLinks();

  const { isBorrower } = useRole();
  const [isEditing, setIsEditing] = useState(false);
  const [taking, setTaking] = useState<'self' | 'lend' | null>(null);
  const [lightboxUrl, setLightboxUrl] = useState<string | null>(null);

  const { data: item, isError, refetch } = useItem(itemId);
  const deleteMutation = useDeleteItem();
  const checkOutMutation = useCheckOutItem();
  const { reset: resetDelete } = deleteMutation;
  const { reset: resetCheckOut } = checkOutMutation;

  useEffect(() => {
    setIsEditing(false);
    setTaking(null);
    setLightboxUrl(null);
    resetDelete();
    resetCheckOut();
  }, [itemId, resetDelete, resetCheckOut]);

  const close = () => navigate(closeLink());

  // Escape and outside clicks back out one layer at a time.
  const handleClose = () => {
    if (lightboxUrl) setLightboxUrl(null);
    else close();
  };

  const handleDelete = () => {
    if (!item) return;
    deleteMutation.mutate(item.id, {
      onSuccess: () => {
        close();
        showToast(`Deleted ${item.name}`);
      },
    });
  };

  const canTake = !!item?.available && !taking;
  const actionError = deleteMutation.error || checkOutMutation.error;

  return (
    <Modal open={itemId > 0} onClose={handleClose} title={isEditing ? 'edit item' : item?.name ?? 'item'}>
      {item && isEditing ? (
        <ItemForm initialData={item} onSubmit={() => setIsEditing(false)} onCancel={() => setIsEditing(false)} />
      ) : item ? (
        <>
          <div className="space-y-6 p-5">
            {item.checked_out_at ? (
              <p className="text-title">
                {item.checked_out_from ? (
                  <>
                    belongs in <PlacePath place={item.checked_out_from} />
                  </>
                ) : (
                  'checked out, and it had no place'
                )}
              </p>
            ) : (
              <div>
                <p className="text-title">
                  <PlacePath place={item.location} />
                </p>
                {item.loans.length > 0 && (
                  <p className="mt-1 text-sm text-muted">
                    {formatNumber(item.available)} of {formatNumber(item.quantity)} here
                  </p>
                )}
              </div>
            )}

            {item.training && (
              <p className="break-words">
                Only for people trained for{' '}
                {isBorrower ? (
                  item.training.name
                ) : (
                  <Link to="/training" className="link">
                    {item.training.name}
                  </Link>
                )}
                .
              </p>
            )}

            {taking === 'self' && <TakeForm item={item} onDone={() => setTaking(null)} />}
            {taking === 'lend' && <LendForm item={item} onDone={() => setTaking(null)} />}
            <LoansPanel item={item} />

            {item.attachments.length > 0 && (
              <div className="flex flex-wrap gap-2">
                {item.attachments.map((attachment) => (
                  <button
                    key={attachment.id}
                    type="button"
                    onClick={() => setLightboxUrl(attachment.url)}
                    aria-label="View photo"
                    className="rounded-md border hover:border-blue-ink"
                  >
                    <AuthenticatedImage
                      src={attachment.thumbnail_url}
                      alt=""
                      className="h-24 w-24 rounded-md object-cover"
                    />
                  </button>
                ))}
              </div>
            )}

            {item.description && <p className="max-w-prose whitespace-pre-line break-words">{item.description}</p>}

            <Readouts
              size="sm"
              tone="green"
              readouts={[
                { label: 'quantity', value: formatNumber(item.quantity) },
                ...(item.cost > 0 ? [{ label: 'cost each', value: formatMoney(item.cost) }] : []),
                ...(item.cost > 0 && item.quantity !== 1
                  ? [{ label: 'total value', value: formatMoney(item.cost * item.quantity) }]
                  : []),
              ]}
            />

            <dl className="grid gap-5 sm:grid-cols-2">
              {!item.cost && !isBorrower && <Fact label="cost each">not set</Fact>}
              {item.brand && <Fact label="brand">{item.brand}</Fact>}
              {item.model && <Fact label="model">{item.model}</Fact>}
              {item.serial_number && <Fact label="serial number">{item.serial_number}</Fact>}
              {item.purchase_date && <Fact label="bought on">{formatDay(item.purchase_date)}</Fact>}
              {item.warranty_until && <Fact label="warranty ends">{formatDay(item.warranty_until)}</Fact>}
              <Fact label="added">{formatDateTime(item.created_at)}</Fact>
              <Fact label="last changed">{formatDateTime(item.updated_at)}</Fact>
            </dl>

            {/* The backend rejects non-http(s) schemes on save, but this
                renders raw user data into a real href - unlike text
                content, React doesn't sanitize attribute values, so a
                javascript: URL here would execute on click. Re-check
                client-side too rather than trusting that every path
                that can write this field went through that validator. */}
            {item.url && /^https?:\/\//i.test(item.url) && (
              <a href={item.url} target="_blank" rel="noopener noreferrer" className="link block truncate">
                {item.url}
              </a>
            )}

            {item.tags.length > 0 && (
              <div className="flex flex-wrap gap-2">
                {item.tags.map((tag) => (
                  <TagBadge key={tag.id} tag={tag.name} />
                ))}
              </div>
            )}

            {!isBorrower && (
              <Link to={`/labels?show=items&for=${item.id}`} className="link inline-block text-sm">
                print a QR label
              </Link>
            )}

            {!isBorrower && <LoanHistory itemId={item.id} />}
          </div>

          <div className="flex flex-wrap items-center gap-2 border-t px-5 py-4 empty:hidden">
            {!isBorrower && (
              <>
                <ConfirmButton
                  confirmLabel="press again to delete"
                  onConfirm={handleDelete}
                  disabled={deleteMutation.isLoading}
                  className="-ml-4 mr-auto"
                >
                  {deleteMutation.isLoading ? 'deleting…' : 'delete'}
                </ConfirmButton>
                <Button icon={PencilIcon} onClick={() => setIsEditing(true)}>
                  edit
                </Button>
                {canTake && <Button onClick={() => setTaking('lend')}>lend to someone</Button>}
              </>
            )}
            {canTake && (
              <Button
                variant="primary"
                icon={OutPictogram}
                onClick={() =>
                  item.available > 1 ? setTaking('self') : checkOutMutation.mutate({ id: item.id, data: { quantity: 1 } })
                }
                disabled={checkOutMutation.isLoading}
              >
                {checkOutMutation.isLoading ? 'checking out…' : 'check out'}
              </Button>
            )}
            {actionError && (
              <p role="alert" className="w-full text-sm text-danger">
                {errorMessage(actionError, "That didn't work. Please try again.")}
              </p>
            )}
          </div>
        </>
      ) : isError ? (
        <ErrorState what="this item" onRetry={() => refetch()} />
      ) : (
        <SkeletonRows rows={3} />
      )}

      {lightboxUrl && (
        <div
          className="fixed inset-0 z-[60] flex items-center justify-center bg-black/90 p-4"
          onClick={() => setLightboxUrl(null)}
        >
          <AuthenticatedImage
            src={lightboxUrl}
            alt={item?.name || 'Photo'}
            className="max-h-full min-h-[8rem] min-w-[8rem] max-w-full rounded-md object-contain"
          />
        </div>
      )}
    </Modal>
  );
};

export default ItemDetailModal;
