import { useState } from 'react';
import { PlusIcon, XMarkIcon } from '@heroicons/react/24/outline';
import { useCreateItem, useRemovePhoto, useUpdateItem, useUploadItemPhoto } from '../../hooks/useItems';
import { useTags } from '../../hooks/useTags';
import { errorMessage } from '../../lib/errors';
import AutocompleteInput from '../common/AutocompleteInput';
import AuthenticatedImage from '../common/AuthenticatedImage';
import { Button, Field, TextField } from '../ui';
import PlaceFields, { PlaceNames } from './PlaceFields';
import type { Item, ItemInput } from '../../types';

interface ItemFormProps {
  initialData?: Item;
  defaultPlace?: PlaceNames;
  onSubmit: (item: Item) => void;
  onCancel: () => void;
}

const NO_PLACE: PlaceNames = { area: '', container: '', bin: '' };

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
  });
  const [tags, setTags] = useState<string[]>(initialData?.tags.map((t) => t.name) ?? []);
  const [newTag, setNewTag] = useState('');
  const [nameError, setNameError] = useState('');

  const createMutation = useCreateItem();
  const updateMutation = useUpdateItem();
  const uploadMutation = useUploadItemPhoto();
  const removePhotoMutation = useRemovePhoto();
  const { data: existingTags = [] } = useTags();

  const isSaving = createMutation.isLoading || updateMutation.isLoading;
  const saveError = createMutation.error || updateMutation.error;
  const photoError = uploadMutation.error || removePhotoMutation.error;

  const handleChange = (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => {
    const { name, value } = e.target;
    setFormData((prev) => ({ ...prev, [name]: value }));
    if (name === 'name') setNameError('');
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
      // Includes a tag that was typed but never confirmed with "add".
      tags: withTag(newTag),
    };

    // Sending any place on an update counts as putting the item there, which
    // for a checked-out item would check it in and forget where it came from.
    const placeChanged = (['area', 'container', 'bin'] as const).some((level) => place[level] !== initialPlace[level]);
    if (!isEditing || placeChanged) Object.assign(data, place);

    try {
      onSubmit(
        initialData
          ? await updateMutation.mutateAsync({ id: initialData.id, data })
          : await createMutation.mutateAsync(data)
      );
    } catch {
      // Shown from the mutation's own error state, above the buttons.
    }
  };

  return (
    <form onSubmit={handleSubmit} noValidate>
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
