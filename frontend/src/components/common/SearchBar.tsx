import { useEffect, useId, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { MagnifyingGlassIcon } from '@heroicons/react/24/outline';
import { useSearchAutocomplete } from '../../hooks/useSearchAutocomplete';
import { cx } from '../../lib/cx';
import { locationPath, tagPath } from '../../lib/links';

interface Option {
  key: string;
  group: string;
  label: string;
  detail?: string | null;
  to: string;
}

const itemSearchPath = (query: string) => `/items?search=${encodeURIComponent(query)}`;

const SearchBar = () => {
  const [query, setQuery] = useState('');
  const [isOpen, setIsOpen] = useState(false);
  const [highlighted, setHighlighted] = useState(-1);
  const navigate = useNavigate();
  const inputRef = useRef<HTMLInputElement>(null);
  const listId = useId();

  const { data, isFetching } = useSearchAutocomplete(query);

  const options: Option[] = data
    ? [
        ...data.items.map((name) => ({ key: `i-${name}`, group: 'items', label: name, to: itemSearchPath(name) })),
        ...data.areas.map((l) => ({
          key: `l-${l.id}`,
          group: 'areas',
          label: l.name,
          to: locationPath({ id: l.id, type: 'area' }),
        })),
        ...data.containers.map((l) => ({
          key: `l-${l.id}`,
          group: 'containers',
          label: l.name,
          detail: l.parent_name,
          to: locationPath({ id: l.id, type: 'container' }),
        })),
        ...data.bins.map((l) => ({
          key: `l-${l.id}`,
          group: 'bins',
          label: l.name,
          detail: l.parent_name,
          to: locationPath({ id: l.id, type: 'bin' }),
        })),
        ...data.tags.map((t) => ({ key: `t-${t.id}`, group: 'tags', label: t.name, to: tagPath(t.name) })),
      ]
    : [];

  // "/" or Cmd/Ctrl+K jumps to search from anywhere that isn't a text field.
  useEffect(() => {
    const handleShortcut = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      const isTyping = target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName);
      const isShortcut = (e.key === 'k' && (e.metaKey || e.ctrlKey)) || (e.key === '/' && !isTyping);
      if (!isShortcut || document.querySelector('[role="dialog"]')) return;
      e.preventDefault();
      inputRef.current?.focus();
    };
    document.addEventListener('keydown', handleShortcut);
    return () => document.removeEventListener('keydown', handleShortcut);
  }, []);

  const go = (to: string) => {
    setIsOpen(false);
    setQuery('');
    inputRef.current?.blur();
    navigate(to);
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown' && options.length > 0) {
      e.preventDefault();
      setIsOpen(true);
      setHighlighted((prev) => (prev + 1) % options.length);
    } else if (e.key === 'ArrowUp' && options.length > 0) {
      e.preventDefault();
      setHighlighted((prev) => (prev <= 0 ? options.length - 1 : prev - 1));
    } else if (e.key === 'Escape') {
      setIsOpen(false);
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const option = isOpen ? options[highlighted] : undefined;
    if (option) go(option.to);
    else if (query.trim()) go(itemSearchPath(query.trim()));
  };

  const showList = isOpen && query.trim().length > 1;

  return (
    <form role="search" onSubmit={handleSubmit} className="relative min-w-0 flex-1 md:max-w-xl">
      <MagnifyingGlassIcon
        className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted"
        aria-hidden
      />
      <input
        ref={inputRef}
        type="text"
        role="combobox"
        aria-label="Search items, places and tags"
        aria-expanded={showList}
        aria-controls={listId}
        aria-activedescendant={showList && highlighted >= 0 ? `${listId}-${highlighted}` : undefined}
        autoComplete="off"
        placeholder="find anything"
        value={query}
        onChange={(e) => {
          setQuery(e.target.value);
          setIsOpen(true);
          setHighlighted(-1);
        }}
        onFocus={() => setIsOpen(true)}
        onBlur={() => setIsOpen(false)}
        onKeyDown={handleKeyDown}
        className="input !pl-9 md:!pr-10"
      />
      <kbd
        aria-hidden
        className="pointer-events-none absolute right-3 top-1/2 hidden -translate-y-1/2 rounded-sm border px-1.5 font-sans text-label text-muted md:block"
      >
        /
      </kbd>

      {showList && (
        <div
          id={listId}
          role="listbox"
          // Keeps focus in the input, so blur doesn't close the list before the click lands.
          onMouseDown={(e) => e.preventDefault()}
          className="absolute inset-x-0 z-30 mt-2 max-h-96 overflow-y-auto rounded-lg border border-blue bg-surface py-2"
        >
          {options.map((option, index) => (
            <div key={option.key}>
              {option.group !== options[index - 1]?.group && (
                <p className="px-4 pb-1 pt-2 text-label text-muted">{option.group}</p>
              )}
              <div
                id={`${listId}-${index}`}
                role="option"
                aria-selected={index === highlighted}
                onMouseEnter={() => setHighlighted(index)}
                onClick={() => go(option.to)}
                className={cx('cursor-pointer truncate px-4 py-2', index === highlighted && 'bg-blue text-white')}
              >
                {option.label}
                {option.detail && <span className="opacity-70"> in {option.detail}</span>}
              </div>
            </div>
          ))}
          {options.length === 0 && (
            <p className="px-4 py-2 text-muted">{isFetching || !data ? 'searching…' : `nothing called “${query.trim()}”`}</p>
          )}
        </div>
      )}
    </form>
  );
};

export default SearchBar;
