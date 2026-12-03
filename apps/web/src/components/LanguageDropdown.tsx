"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Check, ChevronDown, Globe } from "lucide-react";
import {
  LOCALE_LABELS,
  SUPPORTED_LOCALES,
  type SupportedLocale,
} from "@/i18n/dictionaries";

interface LanguageDropdownProps {
  locale: SupportedLocale;
  currentPathSuffix?: string;
}

/**
 * Accessible dropdown language switcher (English / Hindi / Malayalam) that preserves
 * active query parameters (service, topic, etc.) across mid-conversation switches (Page 3).
 */
export function LanguageDropdown({ locale, currentPathSuffix = "" }: LanguageDropdownProps) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    function handleOutsideClick(e: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") setOpen(false);
    }
    document.addEventListener("mousedown", handleOutsideClick);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handleOutsideClick);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, []);

  function selectLocale(nextLocale: SupportedLocale) {
    setOpen(false);
    if (nextLocale === locale) return;
    const suffix = currentPathSuffix ? `/${currentPathSuffix.replace(/^\//, "")}` : "";
    const qs = searchParams?.toString();
    const target = `/${nextLocale}${suffix}${qs ? `?${qs}` : ""}`;
    router.push(target);
  }

  return (
    <div ref={containerRef} className="lang-dropdown">
      <button
        type="button"
        className="lang-dropdown-trigger"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label="Select portal language"
        onClick={() => setOpen((prev) => !prev)}
      >
        <Globe size={16} aria-hidden="true" />
        <span>{LOCALE_LABELS[locale]}</span>
        <ChevronDown
          size={15}
          aria-hidden="true"
          style={{
            transform: open ? "rotate(180deg)" : "rotate(0deg)",
            transition: "transform 0.18s ease",
          }}
        />
      </button>

      {open && (
        <ul className="lang-dropdown-menu" role="listbox" aria-label="Available languages">
          {SUPPORTED_LOCALES.map((loc) => {
            const active = loc === locale;
            return (
              <li key={loc} role="option" aria-selected={active}>
                <button
                  type="button"
                  lang={loc}
                  className={`lang-dropdown-item ${active ? "active" : ""}`}
                  onClick={() => selectLocale(loc)}
                >
                  <span>{LOCALE_LABELS[loc]}</span>
                  {active && <Check size={15} aria-hidden="true" />}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
