import { useState } from 'react';
import { useMutation, useQueryClient } from 'react-query';
import { useCreateItem, useUpdateItem } from '../../hooks/useItems';
import { useTags } from '../../hooks/useTags';
import { useAreas } from '../../hooks/useAreas';
import { useContainers } from '../../hooks/useContainers';
import { useBins } from '../../hooks/useBins';
import { useRecentLocations } from '../../hooks/useRecentLocations';
import AutocompleteInput from '../common/AutocompleteInput';
import AuthenticatedImage from '../common/AuthenticatedImage';
import { attachmentsAPI } from '../../api/api';
import type { Item } from '../../types';

interface ItemFormProps {
  initialData?: Item;
  onSubmit: () => void;
  onCancel: () => void;
}

const ItemForm = ({ initialData, onSubmit, onCancel }: ItemFormProps) => {
  const isEditing = !!initialData;

  const [formData, setFormData] = useState({
    name: initialData?.name || '',
    description: initialData?.description || '',
    area: initialData?.location?.area?.name || '',
    container: initialData?.location?.container?.name || '',
    bin: initialData?.location?.bin?.name || '',
    quantity: initialData?.quantity || 1,
    cost: initialData?.cost || 0,
    url: initialData?.url || '',
    tags: initialData?.tags?.map((t) => t.name) || [],
  });

  const [newTag, setNewTag] = useState('');
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [uploadError, setUploadError] = useState<string | null>(null);

  const createMutation = useCreateItem();
  const updateMutation = useUpdateItem();

  const queryClient = useQueryClient();
  const itemId = initialData?.id;

  const uploadMutation = useMutation((file: File) => attachmentsAPI.uploadForItem(itemId!, file), {
    onSuccess: () => {
      setUploadError(null);
      queryClient.invalidateQueries(['item', itemId]);
    },
    onError: (err: any) => {
      setUploadError(err?.response?.data?.detail || 'Failed to upload photo.');
    },
  });

  const deletePhotoMutation = useMutation(attachmentsAPI.remove, {
    onSuccess: () => queryClient.invalidateQueries(['item', itemId]),
  });

  const handlePhotoSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) uploadMutation.mutate(file);
    e.target.value = '';
  };
  const { data: existingTags = [] } = useTags();
  const { data: areas = [] } = useAreas();
  const selectedArea = areas.find((a) => a.name === formData.area);
  // -1 is not a real location id, so until an area is picked this scopes
  // the query to zero results instead of falling back to "all containers".
  const { data: containers = [] } = useContainers({ area_id: selectedArea?.id ?? -1 });
  const selectedContainer = containers.find((c) => c.name === formData.container);
  const { data: bins = [] } = useBins({ container_id: selectedContainer?.id ?? -1 });
  const existingTagNames = existingTags.map((t) => t.name);

  // Recent locations only make sense while creating - an edit already has
  // its own area/container/bin filled in from the item being edited.
  const { data: recentLocations = [] } = useRecentLocations(!isEditing);

  const dedupeOrdered = (values: (string | undefined)[]) => {
    const seen = new Set<string>();
    const result: string[] = [];
    for (const value of values) {
      if (value && !seen.has(value)) {
        seen.add(value);
        result.push(value);
      }
    }
    return result;
  };

  // Recently used names come first (most recent first), then the rest of
  // the normal alphabetical list with those names filtered out.
  const withRecentFirst = (recent: string[], rest: string[]) => [
    ...recent,
    ...rest.filter((name) => !recent.includes(name)),
  ];

  const recentAreaNames = dedupeOrdered(recentLocations.map((l) => l.area?.name));
  const recentContainerNames = dedupeOrdered(recentLocations.map((l) => l.container?.name));
  const recentBinNames = dedupeOrdered(recentLocations.map((l) => l.bin?.name));

  const areaSuggestions = withRecentFirst(recentAreaNames, areas.map((a) => a.name));
  const containerSuggestions = withRecentFirst(recentContainerNames, containers.map((c) => c.name));
  const binSuggestions = withRecentFirst(recentBinNames, bins.map((b) => b.name));

  const validateForm = () => {
    const newErrors: Record<string, string> = {};
    
    if (!formData.name.trim()) {
      newErrors.name = 'Name is required';
    }
    
    setErrors(newErrors);
    return Object.keys(newErrors).length === 0;
  };

  const handleChange = (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => {
    const { name, value } = e.target;
    
    setFormData(prev => ({
      ...prev,
      [name]: value
    }));
    
    if (errors[name]) {
      setErrors(prev => ({ ...prev, [name]: '' }));
    }
  };

  const handleNumberChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const { name, value } = e.target;
    const numValue = name === 'cost' ? parseFloat(value) : parseInt(value);
    
    setFormData(prev => ({
      ...prev,
      [name]: isNaN(numValue) ? 0 : numValue
    }));
  };

  const handleAddTag = () => {
    const trimmedTag = newTag.trim();
    if (trimmedTag && !formData.tags.includes(trimmedTag)) {
      setFormData(prev => ({
        ...prev,
        tags: [...prev.tags, trimmedTag]
      }));
      setNewTag('');
    }
  };

  const handleRemoveTag = (tag: string) => {
    setFormData(prev => ({
      ...prev,
      tags: prev.tags.filter(t => t !== tag)
    }));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    
    if (!validateForm()) return;
    
    try {
      if (isEditing && initialData) {
        await updateMutation.mutateAsync({
          id: initialData.id,
          data: formData
        });
      } else {
        await createMutation.mutateAsync(formData);
      }
      
      onSubmit();
    } catch (error) {
      console.error('Error saving item:', error);
      alert('Failed to save item. Please try again.');
    }
  };

  return (
    <form onSubmit={handleSubmit} className="p-4 space-y-4">
      <div>
        <label htmlFor="name" className="block text-sm font-medium text-gray-700 dark:text-gray-300">
          Name *
        </label>
        <input
          type="text"
          id="name"
          name="name"
          value={formData.name}
          onChange={handleChange}
          className={`mt-1 block w-full rounded-md shadow-sm ${
            errors.name
              ? 'border-red-300 focus:border-red-500 focus:ring-red-500'
              : 'border-gray-300 focus:border-blue-500 focus:ring-blue-500'
          } dark:bg-gray-700 dark:border-gray-600 dark:text-white`}
        />
        {errors.name && <p className="mt-1 text-sm text-red-600">{errors.name}</p>}
      </div>

      <div>
        <label htmlFor="description" className="block text-sm font-medium text-gray-700 dark:text-gray-300">
          Description
        </label>
        <textarea
          id="description"
          name="description"
          rows={3}
          value={formData.description}
          onChange={handleChange}
          className="mt-1 block w-full rounded-md border-gray-300 shadow-sm focus:border-blue-500 focus:ring-blue-500 dark:bg-gray-700 dark:border-gray-600 dark:text-white"
        />
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <AutocompleteInput
          id="area"
          name="area"
          label="Area"
          value={formData.area}
          onChange={handleChange}
          onSelect={(value) => setFormData(prev => ({ ...prev, area: value, container: '', bin: '' }))}
          suggestions={areaSuggestions}
          placeholder="Select or enter area"
          nextFieldId="container"
        />

        <AutocompleteInput
          id="container"
          name="container"
          label="Container"
          value={formData.container}
          onChange={handleChange}
          onSelect={(value) => setFormData(prev => ({ ...prev, container: value, bin: '' }))}
          suggestions={containerSuggestions}
          placeholder="Select or enter container"
          nextFieldId="bin"
        />

        <AutocompleteInput
          id="bin"
          name="bin"
          label="Bin"
          value={formData.bin}
          onChange={handleChange}
          onSelect={(value) => setFormData(prev => ({ ...prev, bin: value }))}
          suggestions={binSuggestions}
          placeholder="Select or enter bin"
          nextFieldId="quantity"
        />
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div>
          <label htmlFor="quantity" className="block text-sm font-medium text-gray-700 dark:text-gray-300">
            Quantity
          </label>
          <input
            type="number"
            id="quantity"
            name="quantity"
            min="0"
            step="1"
            value={formData.quantity}
            onChange={handleNumberChange}
            className="mt-1 block w-full rounded-md border-gray-300 shadow-sm focus:border-blue-500 focus:ring-blue-500 dark:bg-gray-700 dark:border-gray-600 dark:text-white"
          />
        </div>

        <div>
          <label htmlFor="cost" className="block text-sm font-medium text-gray-700 dark:text-gray-300">
            Cost ($)
          </label>
          <input
            type="number"
            id="cost"
            name="cost"
            min="0"
            step="0.01"
            value={formData.cost}
            onChange={handleNumberChange}
            className="mt-1 block w-full rounded-md border-gray-300 shadow-sm focus:border-blue-500 focus:ring-blue-500 dark:bg-gray-700 dark:border-gray-600 dark:text-white"
          />
        </div>
      </div>

      <div>
        <label htmlFor="url" className="block text-sm font-medium text-gray-700 dark:text-gray-300">
          URL
        </label>
        <input
          type="text"
          id="url"
          name="url"
          value={formData.url}
          onChange={handleChange}
          className="mt-1 block w-full rounded-md border-gray-300 shadow-sm focus:border-blue-500 focus:ring-blue-500 dark:bg-gray-700 dark:border-gray-600 dark:text-white"
        />
      </div>

      <div>
        <label className="block text-sm font-medium text-gray-700 dark:text-gray-300">
          Tags
        </label>
        <div className="flex mt-1">
          <div className="flex-grow">
            <AutocompleteInput
              id="tag-input"
              name="tag"
              label=""
              value={newTag}
              onChange={(e) => setNewTag(e.target.value)}
              onSelect={(value) => {
                setNewTag(value);
                // Automatically add tag when selected from autocomplete
                if (value && !formData.tags.includes(value)) {
                  setFormData(prev => ({
                    ...prev,
                    tags: [...prev.tags, value]
                  }));
                  setNewTag('');
                }
              }}
              suggestions={existingTagNames.filter(tag => !formData.tags.includes(tag))}
              placeholder="Add a tag"
              // After adding a tag, focus stays in the tag input field
              // since we may want to add multiple tags
            />
          </div>
          <button
            type="button"
            onClick={handleAddTag}
            className="ml-2 mt-1 px-4 py-2 border border-gray-300 bg-gray-50 text-gray-700 rounded-md hover:bg-gray-100 dark:bg-gray-600 dark:border-gray-600 dark:text-white dark:hover:bg-gray-500"
          >
            Add
          </button>
        </div>

        {/* Display selected tags */}
        <div className="mt-2 flex flex-wrap gap-2">
          {formData.tags.map((tag, index) => (
            <span
              key={index}
              className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-purple-100 text-purple-800 dark:bg-purple-900 dark:text-purple-200"
            >
              {tag}
              <button
                type="button"
                onClick={() => handleRemoveTag(tag)}
                className="ml-1 flex-shrink-0 h-4 w-4 rounded-full inline-flex items-center justify-center text-purple-600 dark:text-purple-300 hover:bg-purple-200 dark:hover:bg-purple-800"
              >
                ×
              </button>
            </span>
          ))}
        </div>
      </div>

      {isEditing && initialData && (
        <div>
          <label className="block text-sm font-medium text-gray-700 dark:text-gray-300">
            Photos
          </label>
          <div className="mt-2 flex flex-wrap gap-3">
            {initialData.attachments.map((attachment) => (
              <div key={attachment.id} className="relative group">
                <AuthenticatedImage
                  src={attachment.thumbnail_url}
                  alt={initialData.name}
                  className="w-20 h-20 object-cover rounded-md border dark:border-gray-600"
                />
                <button
                  type="button"
                  onClick={() => {
                    if (window.confirm('Remove this photo?')) {
                      deletePhotoMutation.mutate(attachment.id);
                    }
                  }}
                  className="absolute -top-2 -right-2 h-5 w-5 flex items-center justify-center rounded-full bg-red-600 text-white text-xs opacity-0 group-hover:opacity-100 transition-opacity"
                  aria-label="Remove photo"
                >
                  ×
                </button>
              </div>
            ))}

            <label className="w-20 h-20 flex items-center justify-center border-2 border-dashed border-gray-300 dark:border-gray-600 rounded-md cursor-pointer hover:border-blue-400 dark:hover:border-blue-500 transition-colors">
              <span className="text-2xl text-gray-400">+</span>
              <input
                type="file"
                accept="image/jpeg,image/png,image/webp"
                className="hidden"
                onChange={handlePhotoSelect}
              />
            </label>
          </div>
          {uploadMutation.isLoading && (
            <p className="mt-1 text-xs text-gray-500 dark:text-gray-400">Uploading...</p>
          )}
          {uploadError && <p className="mt-1 text-xs text-red-600 dark:text-red-400">{uploadError}</p>}
        </div>
      )}

      <div className="flex justify-end gap-3 pt-4 border-t dark:border-gray-700">
        <button
          type="button"
          onClick={onCancel}
          className="btn btn-secondary"
        >
          Cancel
        </button>
        <button
          type="submit"
          className="btn btn-primary"
          disabled={createMutation.isLoading || updateMutation.isLoading}
        >
          {createMutation.isLoading || updateMutation.isLoading
            ? 'Saving...'
            : isEditing
              ? 'Update Item'
              : 'Create Item'}
        </button>
      </div>
    </form>
  );
};

export default ItemForm;
