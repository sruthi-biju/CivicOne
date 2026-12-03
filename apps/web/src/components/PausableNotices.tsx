"use client";

import { useState } from "react";
import { Bell, CalendarClock, Pause, Play } from "lucide-react";
import { DICTIONARIES, type SupportedLocale } from "@/i18n/dictionaries";

export interface PublicNoticeItem {
  id: string;
  service_code: string | null;
  severity: string;
  title: string;
  body: string;
  source_office: string;
  source_url: string | null;
  published_at: string;
  expires_at: string;
}

export function PausableNotices({
  locale,
  notices,
}: {
  locale: SupportedLocale;
  notices: PublicNoticeItem[];
}) {
  const t = DICTIONARIES[locale];
  const [paused, setPaused] = useState(false);

  if (notices.length === 0) return null;

  return (
    <section aria-labelledby="notices-heading" className="animate-in stagger-1">
      {/* Live Animated Government Notice Ticker with Mandatory WCAG Pause/Play */}
      <div className="notice-ticker-bar">
        <span className="badge badge-detail" style={{ flexShrink: 0 }}>
          <Bell size={13} aria-hidden="true" />
          {t.noticesTitle}
        </span>

        <div className="ticker-viewport" aria-live="polite">
          <div className={`ticker-track ${paused ? "paused" : ""}`}>
            {[...notices, ...notices].map((n, idx) => (
              <span key={`${n.id}-${idx}`} style={{ fontSize: "0.9rem", fontWeight: 600 }}>
                [{n.severity.toUpperCase()}] {n.title} — {n.source_office}
              </span>
            ))}
          </div>
        </div>

        <button
          type="button"
          className="btn btn-secondary"
          style={{ minHeight: "36px", padding: "0.25rem 0.75rem", fontSize: "0.82rem" }}
          aria-pressed={paused}
          onClick={() => setPaused((p) => !p)}
        >
          {paused ? <Play size={14} aria-hidden="true" /> : <Pause size={14} aria-hidden="true" />}
          {paused ? t.noticesResumeLabel : t.noticesPauseLabel}
        </button>
      </div>

      {/* Expandable full dated notice cards */}
      {!paused && (
        <div className="card" style={{ paddingTop: "1rem" }}>
          <h2 id="notices-heading" style={{ marginTop: 0, fontSize: "1.1rem", display: "flex", alignItems: "center", gap: "0.5rem" }}>
            <CalendarClock size={18} aria-hidden="true" />
            {t.noticesTitle}
          </h2>
          <div className="grid-2">
            {notices.map((n) => (
              <article key={n.id} className="alert-warning" style={{ marginBottom: 0 }}>
                <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: "0.5rem" }}>
                  <strong>{n.title}</strong>
                  <span className="badge badge-detail">{n.severity.toUpperCase()}</span>
                </div>
                <p style={{ margin: "0.4rem 0" }}>{n.body}</p>
                <small>
                  Source: {n.source_office} · Published: {n.published_at.slice(0, 10)} · Expires: {n.expires_at.slice(0, 10)}
                </small>
              </article>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
