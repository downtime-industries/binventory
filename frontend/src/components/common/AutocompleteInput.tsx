import { useId, useState, KeyboardEvent } from 'react';
import { cx } from '../../lib/cx';

const MAX_SUGGESTIONS = 10;

interface AutocompleteInputProps {
  id: string;
  name: string;
  label: string;
  value: string;
  onChange: (e: React.ChangeEvent<HTMLInputElement>) => void;
  onSelect: (value: string) => void;
  suggestions: string[];
  placeholder?: string;
  nextFieldId?: string; // ID of the next field to focus after selection
  // Enter pressed with nothing to pick from. Without it, Enter submits the form.
  onEnter?: () => void;
}

const AutocompleteInput = ({
  id,
  name,
  label,
  value,
  onChange,
  onSelect,
  suggestions,
  placeholder,
  nextFieldId,
  onEnter,
}: AutocompleteInputProps) => {
  const [isOpen, setIsOpen] = useState(false);
  const [highlighted, setHighlighted] = useState(0);
  const listId = useId();

  const needle = value.toLowerCase();
  const matches = suggestions.filter((s) => s.toLowerCase().includes(needle)).slice(0, MAX_SUGGESTIONS);
  const exactIndex = matches.findIndex((s) => s.toLowerCase() === needle);
  const showList = isOpen && matches.length > 0;

  const select = (suggestion: string) => {
    onSelect(suggestion);
    setIsOpen(false);
    setHighlighted(0);
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (!showList) {
      if (e.key === 'ArrowDown') {
        e.preventDefault();
        setIsOpen(true);
      } else if (e.key === 'Enter' && onEnter) {
        e.preventDefault();
        onEnter();
      }
      return;
    }

    switch (e.key) {
      case 'ArrowDown':
        e.preventDefault();
        setHighlighted((highlighted + 1) % matches.length);
        break;
      case 'ArrowUp':
        e.preventDefault();
        setHighlighted((highlighted - 1 + matches.length) % matches.length);
        break;
      case 'Tab':
      case 'Enter':
        if (e.shiftKey) break;
        e.preventDefault();
        select(matches[Math.min(highlighted, matches.length - 1)]);
        if (nextFieldId) setTimeout(() => document.getElementById(nextFieldId)?.focus(), 0);
        break;
      case 'Escape':
        // Closes only the list, not the dialog the form is in.
        e.preventDefault();
        e.stopPropagation();
        setIsOpen(false);
        break;
    }
  };

  return (
    <div className="relative min-w-0">
      <label htmlFor={id} className="mb-1.5 block text-label text-muted">
        {label}
      </label>
      <input
        type="text"
        id={id}
        name={name}
        value={value}
        role="combobox"
        aria-expanded={showList}
        aria-controls={listId}
        aria-activedescendant={showList ? `${listId}-${highlighted}` : undefined}
        onChange={(e) => {
          onChange(e);
          setIsOpen(true);
          setHighlighted(0);
        }}
        onFocus={() => {
          setIsOpen(true);
          setHighlighted(Math.max(0, exactIndex));
        }}
        onBlur={() => setIsOpen(false)}
        onKeyDown={handleKeyDown}
        placeholder={placeholder}
        className="input"
        autoComplete="off"
      />

      {showList && (
        <div
          // Keeps focus in the input, so blur doesn't close the list before the click lands.
          onMouseDown={(e) => e.preventDefault()}
          className="absolute inset-x-0 z-20 mt-1 max-h-60 overflow-auto rounded border border-blue bg-surface py-1"
        >
          <ul id={listId} role="listbox">
            {matches.map((suggestion, index) => (
              <li
                key={suggestion}
                id={`${listId}-${index}`}
                role="option"
                aria-selected={index === highlighted}
                onMouseEnter={() => setHighlighted(index)}
                onClick={() => select(suggestion)}
                className={cx('cursor-pointer select-none px-3 py-2', index === highlighted && 'bg-blue text-white')}
              >
                {suggestion}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
};

export default AutocompleteInput;
