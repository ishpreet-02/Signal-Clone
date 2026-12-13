"use client";

import { useEffect, useMemo, useRef, useState, type RefObject } from "react";
import {
  EMOJI_CATALOG,
  EMOJI_CATEGORIES,
  type EmojiCategoryId,
} from "./emoji-data";

type EmojiPickerProps = {
  open: boolean;
  onSelect: (emoji: string) => void;
  onClose: () => void;
  anchorRef?: RefObject<HTMLButtonElement | null>;
};

export default function EmojiPicker({
  open,
  onSelect,
  onClose,
  anchorRef,
}: EmojiPickerProps) {
  const pickerRef = useRef<HTMLDivElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  const [category, setCategory] = useState<EmojiCategoryId>("smileys");
  const [query, setQuery] = useState("");

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: PointerEvent) => {
      const target = event.target as Node | null;
      if (!target) return;
      if (pickerRef.current?.contains(target)) return;
      if (anchorRef?.current?.contains(target)) return;
      onClose();
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
        anchorRef?.current?.focus();
      }
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [anchorRef, onClose, open]);

  const trimmedQuery = query.trim().toLocaleLowerCase();
  const visibleEmojis = useMemo(() => {
    if (!trimmedQuery) {
      return EMOJI_CATALOG.filter((entry) => entry.category === category);
    }
    return EMOJI_CATALOG.filter(
      (entry) =>
        entry.name.toLocaleLowerCase().includes(trimmedQuery) ||
        entry.keywords.includes(trimmedQuery) ||
        entry.emoji === trimmedQuery,
    );
  }, [category, trimmedQuery]);

  if (!open) return null;

  return (
    <div
      ref={pickerRef}
      className="emoji-picker-popover"
      role="dialog"
      aria-label="Emoji picker"
    >
      <div className="emoji-picker-search-row">
        <input
          ref={searchRef}
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Search emoji"
          aria-label="Search emoji"
        />
      </div>
      {!trimmedQuery && (
        <div
          className="emoji-picker-tabs"
          role="tablist"
          aria-label="Emoji categories"
        >
          {EMOJI_CATEGORIES.map((item) => (
            <button
              key={item.id}
              type="button"
              role="tab"
              aria-selected={category === item.id}
              aria-label={item.label}
              title={item.label}
              className={category === item.id ? "is-active" : undefined}
              onClick={() => setCategory(item.id)}
            >
              {item.icon}
            </button>
          ))}
        </div>
      )}
      <div className="emoji-picker-grid" role="listbox" aria-label="Emojis">
        {visibleEmojis.length === 0 ? (
          <p className="emoji-picker-empty">No matching emojis.</p>
        ) : (
          visibleEmojis.map((entry) => (
            <button
              key={`${entry.category}-${entry.emoji}`}
              type="button"
              role="option"
              aria-selected={false}
              aria-label={entry.name}
              title={entry.name}
              className="emoji-picker-item"
              onClick={() => onSelect(entry.emoji)}
            >
              {entry.emoji}
            </button>
          ))
        )}
      </div>
    </div>
  );
}
