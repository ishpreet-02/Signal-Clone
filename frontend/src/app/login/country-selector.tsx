"use client";

import { useEffect, useRef, useState, type KeyboardEvent } from "react";

import { countries, flagClass, type Country } from "./countries";

type Props = { selected: Country; onSelect: (country: Country) => void };

export default function CountrySelector({ selected, onSelect }: Props) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const rootRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  const matching = countries.filter((country) =>
    country.name.toLowerCase().includes(query.trim().toLowerCase()) ||
    country.code.startsWith(query.trim().replace(/^\+/, "")),
  );

  useEffect(() => {
    if (!open) return;
    searchRef.current?.focus();
    function closeOutside(event: PointerEvent) {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    }
    document.addEventListener("pointerdown", closeOutside);
    return () => document.removeEventListener("pointerdown", closeOutside);
  }, [open]);

  useEffect(() => {
    if (open && matching[active]) {
      document.getElementById(`country-option-${matching[active].id}`)?.scrollIntoView({ block: "nearest" });
    }
  }, [active, open, matching]);

  function choose(country: Country) {
    onSelect(country);
    setOpen(false);
    triggerRef.current?.focus();
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Escape") {
      event.preventDefault();
      setOpen(false);
      triggerRef.current?.focus();
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      setActive((current) => Math.max(0, Math.min(matching.length - 1, current + step)));
    } else if (event.key === "Enter" && matching[active]) {
      event.preventDefault();
      choose(matching[active]);
    } else if (event.key === "Tab") {
      setOpen(false);
    }
  }

  return (
    <div className="country-picker" ref={rootRef}>
      <span className="country-label" id="country-label">Country</span>
      <button ref={triggerRef} className="country-trigger" type="button"
        aria-labelledby="country-label country-current" aria-haspopup="listbox" aria-expanded={open}
        onClick={() => { setQuery(""); setActive(0); setOpen(!open); }}>
        <span className={flagClass(selected.id)} aria-hidden="true" />
        <span className="country-name" id="country-current">{selected.name} (+{selected.code})</span>
        <span className="country-chevron" aria-hidden="true">⌄</span>
      </button>
      {open && <div className="country-menu">
        <input ref={searchRef} type="search" role="combobox" aria-label="Search country or calling code"
          aria-expanded="true" aria-controls="country-list" aria-autocomplete="list"
          aria-activedescendant={matching[active] ? `country-option-${matching[active].id}` : undefined}
          placeholder="Search countries" autoComplete="off" value={query}
          onChange={(event) => { setQuery(event.target.value); setActive(0); }}
          onKeyDown={onKeyDown} />
        <div className="country-options" id="country-list" role="listbox" aria-label="Countries">
          {matching.map((country, index) => <div id={`country-option-${country.id}`} key={country.id}
            role="option" aria-selected={country.id === selected.id}
            className={`country-option${index === active ? " is-active" : ""}`}
            onMouseEnter={() => setActive(index)} onMouseDown={(event) => event.preventDefault()}
            onClick={() => choose(country)}>
            <span className={flagClass(country.id)} aria-hidden="true" />
            <span className="country-option-name">{country.name}</span>
            <span className="country-option-code">+{country.code}</span>
            <span className="country-check" aria-hidden="true">{country.id === selected.id ? "✓" : ""}</span>
          </div>)}
          {matching.length === 0 && <p className="country-empty">No matching countries.</p>}
        </div>
      </div>}
    </div>
  );
}
