import { useRef, useState } from 'react';
import { PlusIcon, XMarkIcon } from '@heroicons/react/24/outline';
import { useCreateItem, useRemovePhoto, useUpdateItem, useUploadItemPhoto } from '../../hooks/useItems';
import { useTags } from '../../hooks/useTags';
import { useTrainings } from '../../hooks/useTrainings';
import { errorMessage } from '../../lib/errors';
import AutocompleteInput from '../common/AutocompleteInput';
import AuthenticatedImage from '../common/AuthenticatedImage';
import { Button, Field, TextField } from '../ui';
import AutofillBox from './AutofillBox';
import PlaceFields, { PlaceNames } from './PlaceFields';
import type { AutofillResult, Item, ItemInput } from '../../types';

interface ItemFormProps {
  initialData?: Item;
  defaultPlace?: PlaceNames;
  // photoFailed: the item was saved, but the photo autofill found wasn't.
  onSubmit: (item: Item, photoFailed?: boolean) => void;
  onCancel: () => void;
}

const NO_PLACE: PlaceNames = { area: '', container: '', bin: '' };

const DETAILS = ['brand', 'model', 'serial_number', 'purchase_date', 'warranty_until'] as const;

const toFile = ({ content_type, data }: NonNullable<AutofillResult['photo']>) =>
  new File([Uint8Array.from(atob(data), (c) => c.charCodeAt(0))], `product.${content_type.split('/')[1]}`, {
    type: content_type,
  });

const ItemForm = ({ initialData, defaultPlace = NO_PLACE, onSubmit, onCancel }: ItemFormProps) => {
  const isEditing = !!initialData;
  const isCheckedOut = !!initialData?.checked_out_at;

  const initialPlace: PlaceNames = initialData
    ? {
        area: initialData.location?.area?.name ?? '',
        container: initialData.location?.container?.name ?? '',
        bin: initialData.location?.bin?.name ?? '',
      }
    : defaultPlace;

  const [place, setPlace] = useState(initialPlace);
  // Numbers are kept as typed text so a field can be cleared and retyped.
  const [formData, setFormData] = useState({
    name: initialData?.name ?? '',
    description: initialData?.description ?? '',
    quantity: String(initialData?.quantity ?? 1),
    cost: initialData?.cost ? String(initialData.cost) : '',
    url: initialData?.url ?? '',
    brand: initialData?.brand ?? '',
    model: initialData?.model ?? '',
    serial_number: initialData?.serial_number ?? '',
    purchase_date: initialData?.purchase_date ?? '',
    warranty_until: initialData?.warranty_until ?? '',
  });
  const [showDetails, setShowDetails] = useState(
    () => !!initialData && DETAILS.some((field) => !!initialData[field])
  );
  // What autofill last put in, so another link replaces that but never
  // something the person typed.
  const autofilled = useRef<Partial<Record<keyof typeof formData, string>>>({});
  const autofilledTags = useRef<string[]>([]);
  const [photo, setPhoto] = useState<AutofillResult['photo']>(null);
  const [tags, setTags] = useState<string[]>(initialData?.tags.map((t) => t.name) ?? []);
  const [newTag, setNewTag] = useState('');
  const [nameError, setNameError] = useState('');

  const createMutation = useCreateItem();
  const updateMutation = useUpdateItem();
  const uploadMutation = useUploadItemPhoto();
  const removePhotoMutation = useRemovePhoto();
  const { data: existingTags = [] } = useTags();
  const { data: trainings = [] } = useTrainings();
  const initialTraining = initialData?.training?.id ?? '';
  const [trainingId, setTrainingId] = useState<number | ''>(initialTraining);

  const isSaving =
    createMutation.isLoading || updateMutation.isLoading || (!isEditing && uploadMutation.isLoading);
  const saveError = createMutation.error || updateMutation.error;
  const photoError = uploadMutation.error || removePhotoMutation.error;

  const handleChange = (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => {
    const { name, value } = e.target;
    setFormData((prev) => ({ ...prev, [name]: value }));
    if (name === 'name') setNameError('');
  };

  const handleFill = (result: AutofillResult) => {
    const found = {
      name: result.name,
      description: result.description ?? '',
      cost: result.cost ? String(result.cost) : '',
      url: result.url,
      brand: result.brand ?? '',
      model: result.model ?? '',
    };
    const previous = autofilled.current;
    setFormData((prev) => {
      const next = { ...prev };
      for (const [key, value] of Object.entries(found) as [keyof typeof found, string][]) {
        if (!prev[key] || prev[key] === previous[key]) next[key] = value;
      }
      return next;
    });
    autofilled.current = found;
    const oldTags = autofilledTags.current;
    setTags((prev) => [...new Set([...prev.filter((tag) => !oldTags.includes(tag)), ...result.tags])]);
    autofilledTags.current = result.tags.filter((tag) => !tags.includes(tag) || oldTags.includes(tag));
    setPhoto(result.photo);
    setNameError('');
    if (result.brand || result.model) setShowDetails(true);
  };

  const withTag = (tag: string) => {
    const trimmed = tag.trim();
    return trimmed && !tags.includes(trimmed) ? [...tags, trimmed] : tags;
  };

  const addTag = (tag: string) => {
    setTags(withTag(tag));
    setNewTag('');
  };

  const handlePhotoSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file && initialData) uploadMutation.mutate({ id: initialData.id, file });
    e.target.value = '';
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();

    if (!formData.name.trim()) {
      setNameError('Give the item a name.');
      document.getElementById('item-name')?.focus();
      return;
    }

    const data: ItemInput = {
      name: formData.name.trim(),
      description: formData.description,
      quantity: parseInt(formData.quantity, 10) || 0,
      cost: parseFloat(formData.cost) || 0,
      url: formData.url.trim(),
      brand: formData.brand.trim(),
      model: formData.model.trim(),
      serial_number: formData.serial_number.trim(),
      purchase_date: formData.purchase_date,
      warranty_until: formData.warranty_until,
      // Includes a tag that was typed but never confirmed with "add".
      tags: withTag(newTag),
    };

    // Sending any place on an update counts as putting the item there, which
    // for a checked-out item would check it in and forget where it came from.
    const placeChanged = (['area', 'container', 'bin'] as const).some((level) => place[level] !== initialPlace[level]);
    if (!isEditing || placeChanged) Object.assign(data, place);
    if (trainingId !== initialTraining) data.training_id = trainingId;

    try {
      if (initialData) {
        onSubmit(await updateMutation.mutateAsync({ id: initialData.id, data }));
        return;
      }
      const item = await createMutation.mutateAsync(data);
      const photoFailed =
        !!photo &&
        (await uploadMutation.mutateAsync({ id: item.id, file: toFile(photo) }).then(
          () => false,
          () => true
        ));
      onSubmit(item, photoFailed);
    } catch {
      // Shown from the mutation's own error state, above the buttons.
    }
  };

  return (
    <form onSubmit={handleSubmit} noValidate>
      {!isEditing && <AutofillBox onFill={handleFill} />}
      <div className="space-y-5 p-5">
        <TextField
          id="item-name"
          name="name"
          label="name"
          value={formData.name}
          onChange={handleChange}
          error={nameError}
          autoFocus={!isEditing}
          autoComplete="off"
        />

        {isCheckedOut ? (
          <p className="text-sm text-muted">This item is checked out. Check it in to change where it lives.</p>
        ) : (
          <PlaceFields
            idPrefix="item"
            value={place}
            onChange={setPlace}
            suggestRecent={!isEditing}
            nextFieldId="item-quantity"
          />
        )}

        <div className="grid grid-cols-2 gap-4">
          <TextField
            id="item-quantity"
            name="quantity"
            label="quantity"
            type="number"
            inputMode="numeric"
            min="0"
            step="1"
            value={formData.quantity}
            onChange={handleChange}
          />
          <TextField
            id="item-cost"
            name="cost"
            label="cost each ($)"
            type="number"
            inputMode="decimal"
            min="0"
            step="0.01"
            placeholder="0.00"
            value={formData.cost}
            onChange={handleChange}
          />
        </div>

        <Field id="item-description" label="description">
          <textarea
            id="item-description"
            name="description"
            rows={3}
            value={formData.description}
            onChange={handleChange}
            className="input"
          />
        </Field>

        <TextField
          id="item-url"
          name="url"
          label="link"
          type="url"
          inputMode="url"
          placeholder="https://"
          value={formData.url}
          onChange={handleChange}
        />

        <details open={showDetails} onToggle={(e) => setShowDetails(e.currentTarget.open)}>
          <summary className="cursor-pointer text-label text-muted hover:text-ink">
            brand, serial number and warranty
          </summary>
          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            <TextField
              id="item-brand"
              name="brand"
              label="brand"
              maxLength={200}
              autoComplete="off"
              value={formData.brand}
              onChange={handleChange}
            />
            <TextField
              id="item-model"
              name="model"
              label="model"
              maxLength={200}
              autoComplete="off"
              value={formData.model}
              onChange={handleChange}
            />
            <TextField
              id="item-serial"
              name="serial_number"
              label="serial number"
              maxLength={200}
              autoComplete="off"
              value={formData.serial_number}
              onChange={handleChange}
            />
            <TextField
              id="item-purchased"
              name="purchase_date"
              label="bought on"
              type="date"
              max="9999-12-31"
              value={formData.purchase_date}
              onChange={handleChange}
            />
            <TextField
              id="item-warranty"
              name="warranty_until"
              label="warranty ends"
              type="date"
              max="9999-12-31"
              value={formData.warranty_until}
              onChange={handleChange}
            />
          </div>
        </details>

        <div>
          <div className="flex items-end gap-2">
            <div className="flex-1">
              <AutocompleteInput
                id="item-tag"
                name="tag"
                label="tags"
                value={newTag}
                onChange={(e) => setNewTag(e.target.value)}
                onSelect={addTag}
                onEnter={() => addTag(newTag)}
                suggestions={existingTags.map((t) => t.name).filter((tag) => !tags.includes(tag))}
              />
            </div>
            <Button onClick={() => addTag(newTag)}>add</Button>
          </div>
          {tags.length > 0 && (
            <ul className="mt-3 flex flex-wrap gap-2">
              {tags.map((tag) => (
                <li key={tag} className="inline-flex items-center rounded-sm border border-control pl-3 text-label">
                  {tag}
                  <button
                    type="button"
                    onClick={() => setTags(tags.filter((t) => t !== tag))}
                    aria-label={`Remove tag ${tag}`}
                    className="flex h-7 w-7 items-center justify-center text-muted hover:text-danger"
                  >
                    <XMarkIcon className="h-3.5 w-3.5" aria-hidden />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>

        {(trainings.length > 0 || initialData?.training) && (
          <Field id="item-training" label="training needed to take it">
            <select
              id="item-training"
              className="input"
              value={trainingId}
              onChange={(e) => setTrainingId(e.target.value ? Number(e.target.value) : '')}
            >
              <option value="">none</option>
              {trainings.map((training) => (
                <option key={training.id} value={training.id}>
                  {training.name}
                </option>
              ))}
            </select>
          </Field>
        )}

        {photo && (
          <div>
            <p className="mb-1.5 text-label text-muted">photo from the page</p>
            <div className="relative w-20">
              <img
                src={`data:${photo.content_type};base64,${photo.data}`}
                alt="Product, from the linked page"
                className="h-20 w-20 rounded-md border bg-white object-contain"
              />
              <button
                type="button"
                onClick={() => setPhoto(null)}
                className="absolute -right-2 -top-2 flex h-7 w-7 items-center justify-center rounded border border-control bg-surface text-muted hover:border-danger hover:text-danger"
                aria-label="Don't use this photo"
              >
                <XMarkIcon className="h-3.5 w-3.5" aria-hidden />
              </button>
            </div>
          </div>
        )}

        {initialData && (
          <div>
            <p className="mb-1.5 text-label text-muted">photos</p>
            <div className="flex flex-wrap gap-3">
              {initialData.attachments.map((attachment) => (
                <div key={attachment.id} className="relative">
                  <AuthenticatedImage
                    src={attachment.thumbnail_url}
                    alt={initialData.name}
                    className="h-20 w-20 rounded-md border object-cover"
                  />
                  <button
                    type="button"
                    onClick={() => {
                      if (window.confirm('Remove this photo?')) removePhotoMutation.mutate(attachment.id);
                    }}
                    className="absolute -right-2 -top-2 flex h-7 w-7 items-center justify-center rounded border border-control bg-surface text-muted hover:border-danger hover:text-danger"
                    aria-label="Remove photo"
                  >
                    <XMarkIcon className="h-3.5 w-3.5" aria-hidden />
                  </button>
                </div>
              ))}

              <label className="flex h-20 w-20 cursor-pointer items-center justify-center rounded-md border border-dashed border-control text-muted focus-within:border-blue-ink hover:border-blue-ink hover:text-blue-ink">
                <PlusIcon className="h-5 w-5" aria-hidden />
                <input
                  type="file"
                  aria-label="Add a photo"
                  accept="image/jpeg,image/png,image/webp"
                  className="sr-only"
                  onChange={handlePhotoSelect}
                />
              </label>
            </div>
            {uploadMutation.isLoading && <p className="mt-2 text-label text-muted">uploading…</p>}
            {photoError && (
              <p role="alert" className="mt-2 text-label text-danger">
                {errorMessage(photoError, "Couldn't update the photos. Please try again.")}
              </p>
            )}
          </div>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-end gap-3 border-t px-5 py-4">
        {saveError && (
          <p role="alert" className="mr-auto text-sm text-danger">
            {errorMessage(saveError, "Couldn't save the item. Please try again.")}
          </p>
        )}
        <Button variant="ghost" onClick={onCancel}>
          cancel
        </Button>
        <Button type="submit" variant="primary" disabled={isSaving}>
          {isSaving ? 'saving…' : isEditing ? 'save changes' : 'add item'}
        </Button>
      </div>
    </form>
  );
};

export default ItemForm;
