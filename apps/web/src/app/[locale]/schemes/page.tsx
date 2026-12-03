"use client";

import { use, useState } from "react";
import Link from "next/link";
import { CheckSquare, ChevronRight, Clock, MapPin, ShieldCheck } from "lucide-react";
import { PortalHeader } from "@/components/PortalHeader";
import { SiteFooter } from "@/components/SiteFooter";
import { DICTIONARIES, normalizeLocale } from "@/i18n/dictionaries";
import { apiFetch } from "@/lib/api";

interface SchemeResult {
  scheme_code: string;
  name: string;
  service_code: string;
  match_tier: string;
  criteria_met: number;
  applicable_criteria: number;
  unknown_criteria: string[];
  failed_criteria: string[];
  mandatory_exclusions_triggered: string[];
  review_rights: string;
  source_document_id: string;
}

export default function SchemesPage({ params }: { params: Promise<{ locale: string }> }) {
  const { locale: rawLocale } = use(params);
  const locale = normalizeLocale(rawLocale);
  const t = DICTIONARIES[locale];

  const [wardCode, setWardCode] = useState("");
  const [wardInfo, setWardInfo] = useState<Record<string, string | boolean> | null>(null);
  const [jurisdictionCode, setJurisdictionCode] = useState("ALL");
  const [annualIncome, setAnnualIncome] = useState("");
  const [age, setAge] = useState("");
  const [residentYears, setResidentYears] = useState("");
  const [results, setResults] = useState<SchemeResult[]>([]);
  const [message, setMessage] = useState("");
  const [latencyMs, setLatencyMs] = useState<number | null>(null);

  async function lookupWard() {
    if (!wardCode.trim()) return;
    const res = await apiFetch<Record<string, string | boolean>>(
      `/api/v1/private/wards/${encodeURIComponent(wardCode.trim().toUpperCase())}?locale=${locale}`
    );
    setLatencyMs(res.durationMs);
    if (res.ok && res.data) {
      setWardInfo(res.data);
      setJurisdictionCode(String(res.data.broad_jurisdiction_code || "ALL"));
      setMessage("Responsible municipal office confirmed privately. Zero location history is stored.");
    } else {
      setWardInfo(null);
      setMessage(res.error || "Ward not registered in municipal directory.");
    }
  }

  async function evaluate(e: React.FormEvent) {
    e.preventDefault();
    const attrs: Record<string, number> = {};
    if (annualIncome) attrs.annual_income_inr = Number(annualIncome);
    if (age) attrs.age_years = Number(age);
    if (residentYears) attrs.residency_years = Number(residentYears);

    const res = await apiFetch<{ results: SchemeResult[] }>("/api/v1/private/schemes/evaluate", {
      method: "POST",
      body: JSON.stringify({
        jurisdiction_code: jurisdictionCode,
        locale,
        attributes: attrs,
      }),
    });
    setLatencyMs(res.durationMs);
    if (res.ok && res.data) {
      setResults(res.data.results);
      setMessage(
        res.data.results.length === 0
          ? "No published eligibility rule sets are registered for this jurisdiction yet."
          : `Evaluated ${res.data.results.length} official scheme rule set(s) inside the private rules engine.`
      );
    }
  }

  return (
    <div lang={locale}>
      <PortalHeader locale={locale} currentPathSuffix="schemes" />
      <main id="main-content" className="container animate-in" style={{ paddingTop: "0.75rem" }}>
        <nav aria-label="Breadcrumb" className="breadcrumb">
          <Link href={`/${locale}`}>{t.navHome}</Link>
          <ChevronRight size={14} aria-hidden="true" />
          <span aria-current="page">{t.navSchemes}</span>
        </nav>

        <h2 style={{ marginTop: "0.25rem", display: "flex", alignItems: "center", gap: "0.5rem" }}>
          <CheckSquare size={24} color="var(--teal-700)" aria-hidden="true" />
          {t.navSchemes}
        </h2>
        <p style={{ color: "var(--slate-700)" }}>
          Eligibility checks execute deterministically in the private rules engine. Your personal attributes are never sent to public search.
        </p>

        <section className="card">
          <h3 style={{ marginTop: 0, display: "flex", alignItems: "center", gap: "0.45rem" }}>
            <MapPin size={18} color="var(--teal-700)" aria-hidden="true" />
            1. Confirm Ward / Jurisdiction (Manual Selection First)
          </h3>
          <div style={{ display: "flex", gap: "0.75rem", flexWrap: "wrap", alignItems: "end" }}>
            <div className="field" style={{ flex: "1 1 240px", marginBottom: 0 }}>
              <label htmlFor="ward-code">Manual ward code</label>
              <input
                id="ward-code"
                value={wardCode}
                onChange={(e) => setWardCode(e.target.value)}
                placeholder="Enter registered ward code"
              />
            </div>
            <button type="button" className="btn btn-secondary" onClick={lookupWard}>
              Confirm responsible office
            </button>
          </div>
          {wardInfo && (
            <p className="citation-box" style={{ marginBottom: 0 }}>
              <strong>Office:</strong> {String(wardInfo.responsible_office_name)} · Broad public code:{" "}
              <code>{String(wardInfo.broad_jurisdiction_code)}</code>
            </p>
          )}
        </section>

        <form className="card" onSubmit={evaluate}>
          <h3 style={{ marginTop: 0, display: "flex", alignItems: "center", gap: "0.45rem" }}>
            <ShieldCheck size={18} color="var(--teal-700)" aria-hidden="true" />
            2. Required Eligibility Attributes
          </h3>
          <div className="grid-3">
            <div className="field">
              <label htmlFor="income-input">Annual household income (INR)</label>
              <input
                id="income-input"
                type="number"
                value={annualIncome}
                onChange={(e) => setAnnualIncome(e.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor="age-input">Applicant age (years)</label>
              <input id="age-input" type="number" value={age} onChange={(e) => setAge(e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="residency-input">Years residing in municipality</label>
              <input
                id="residency-input"
                type="number"
                value={residentYears}
                onChange={(e) => setResidentYears(e.target.value)}
              />
            </div>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: "0.75rem", flexWrap: "wrap" }}>
            <button type="submit" className="btn btn-primary">
              Evaluate published eligibility rules
            </button>
            {latencyMs !== null && (
              <span className="badge badge-info">
                <Clock size={13} aria-hidden="true" />
                {latencyMs} ms
              </span>
            )}
          </div>
        </form>

        {message && (
          <p role="status" style={{ fontWeight: 600, color: "var(--teal-700)" }}>
            {message}
          </p>
        )}

        {results.map((r) => (
          <article key={r.scheme_code} className="card card-interactive animate-in">
            <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: "0.5rem" }}>
              <h3 style={{ margin: 0 }}>{r.name}</h3>
              <span className="badge badge-info">{r.match_tier.replace(/_/g, " ").toUpperCase()}</span>
            </div>
            <p>
              <strong>Criteria met:</strong> {r.criteria_met} / {r.applicable_criteria}
              {r.unknown_criteria.length > 0 && ` · Unknown attributes: ${r.unknown_criteria.join(", ")}`}
            </p>
            {r.mandatory_exclusions_triggered.length > 0 && (
              <div className="error-summary">
                <strong>Mandatory exclusions:</strong> {r.mandatory_exclusions_triggered.join("; ")}
              </div>
            )}
            <p style={{ marginBottom: 0 }}>
              <strong>Review &amp; appeal rights:</strong> {r.review_rights} (Source: {r.source_document_id})
            </p>
          </article>
        ))}
      </main>
      <SiteFooter locale={locale} />
    </div>
  );
}
