"use client";

import { use, useEffect, useState } from "react";
import Link from "next/link";
import {
  ChevronRight,
  FileText,
  Lock,
  LogOut,
  Monitor,
  ShieldAlert,
  Trash2,
  UserCheck,
} from "lucide-react";
import { PortalHeader } from "@/components/PortalHeader";
import { SiteFooter } from "@/components/SiteFooter";
import { DICTIONARIES, normalizeLocale } from "@/i18n/dictionaries";
import { apiFetch } from "@/lib/api";

interface DashboardData {
  resident_name: string;
  shared_device_mode: boolean;
  integrations: {
    crm_connected: boolean;
    appointments_connected: boolean;
    documents_connected: boolean;
  };
  cases: Array<{
    tracking_reference: string;
    official_case_id: string | null;
    service_code: string;
    submission_state: string;
    public_status: string;
    completed_steps: string[];
    pending_office: string | null;
    next_action: string | null;
    last_refresh: string | null;
    published_due_date: string | null;
  }>;
  saved_conversations: Array<{ id: string; title: string; service_code: string | null; updated_at: string }>;
  portal_notifications: Array<{ id: string; message: string; portal_path: string; status: string }>;
}

export default function PrivateDashboardPage({ params }: { params: Promise<{ locale: string }> }) {
  const { locale: rawLocale } = use(params);
  const locale = normalizeLocale(rawLocale);
  const t = DICTIONARIES[locale];

  const [dashboard, setDashboard] = useState<DashboardData | null>(null);
  const [unauthenticated, setUnauthenticated] = useState(false);
  const [loading, setLoading] = useState(true);
  const [sharedDevice, setSharedDevice] = useState(false);
  const [deletionReceipt, setDeletionReceipt] = useState<Record<string, unknown> | null>(null);

  useEffect(() => {
    void (async () => {
      const res = await apiFetch<DashboardData>("/api/v1/private/dashboard");
      setLoading(false);
      if (res.status === 401 || !res.ok) {
        setUnauthenticated(true);
      } else if (res.data) {
        setDashboard(res.data);
        setSharedDevice(res.data.shared_device_mode);
      }
    })();
  }, []);

  async function handleSignOut() {
    await apiFetch("/api/v1/auth/signout", { method: "POST" });
    setDashboard(null);
    setUnauthenticated(true);
  }

  async function handleDeleteSavedHistory() {
    const res = await apiFetch<Record<string, unknown>>("/api/v1/private/deletions", {
      method: "POST",
      body: JSON.stringify({ scope: ["conversations", "drafts", "attachments"] }),
    });
    if (res.ok && res.data) {
      setDeletionReceipt(res.data);
    }
  }

  return (
    <div lang={locale}>
      <PortalHeader locale={locale} currentPathSuffix="private" />
      <main id="main-content" className="container animate-in" style={{ paddingTop: "0.75rem" }}>
        <nav aria-label="Breadcrumb" className="breadcrumb">
          <Link href={`/${locale}`}>{t.navHome}</Link>
          <ChevronRight size={14} aria-hidden="true" />
          <span aria-current="page">{t.navPrivate}</span>
        </nav>

        <h2 style={{ marginTop: "0.25rem", display: "flex", alignItems: "center", gap: "0.5rem" }}>
          <Lock size={24} color="var(--teal-700)" aria-hidden="true" />
          {t.navPrivate}
        </h2>

        {loading && <div className="skeleton skeleton-card" aria-busy="true" />}

        {!loading && unauthenticated && (
          <section className="card">
            <h3 style={{ marginTop: 0, display: "flex", alignItems: "center", gap: "0.5rem" }}>
              <UserCheck size={20} color="var(--teal-700)" aria-hidden="true" />
              {t.privateTransitionTitle}
            </h3>
            <p>{t.privateTransitionExplain}</p>
            <div className="field">
              <label style={{ display: "flex", alignItems: "center", gap: "0.55rem", cursor: "pointer" }}>
                <input
                  type="checkbox"
                  checked={sharedDevice}
                  onChange={(e) => setSharedDevice(e.target.checked)}
                  style={{ width: "20px", minHeight: "20px" }}
                />
                <Monitor size={16} aria-hidden="true" />
                {t.sharedDeviceModeLabel}
              </label>
            </div>
            <div className="alert-warning">
              <strong>Agency Identity Provider Status:</strong> {t.unconnectedServiceNotice}
            </div>
            <p style={{ marginBottom: 0, color: "var(--slate-700)" }}>
              If sign-in fails or you need assisted access, contact the municipal service desk directly or visit an in-person citizen service counter.
            </p>
          </section>
        )}

        {dashboard && (
          <>
            {dashboard.shared_device_mode && (
              <div className="alert-warning" role="status">
                <ShieldAlert size={16} aria-hidden="true" /> {t.sharedDeviceWarning}
              </div>
            )}

            <div className="card" style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: "1rem", alignItems: "center" }}>
              <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
                <UserCheck size={18} color="var(--teal-700)" aria-hidden="true" />
                <strong>Signed in as:</strong> {dashboard.resident_name}
              </div>
              <div style={{ display: "flex", gap: "0.75rem", flexWrap: "wrap" }}>
                <button type="button" className="btn btn-secondary" onClick={handleDeleteSavedHistory}>
                  <Trash2 size={16} aria-hidden="true" />
                  Delete my saved chats &amp; drafts
                </button>
                <button type="button" className="btn btn-danger" onClick={handleSignOut}>
                  <LogOut size={16} aria-hidden="true" />
                  {t.signOutClear}
                </button>
              </div>
            </div>

            {deletionReceipt && (
              <section className="card" role="status">
                <h3 style={{ marginTop: 0 }}>Deletion Evidence Receipt</h3>
                <p>{t.officialRecordsNotice}</p>
                <pre style={{ overflowX: "auto", background: "var(--slate-100)", padding: "0.75rem", borderRadius: "6px" }}>
                  {JSON.stringify(deletionReceipt, null, 2)}
                </pre>
              </section>
            )}

            <section className="card">
              <h3 style={{ marginTop: 0 }}>Verified Departmental Integrations</h3>
              <div className="grid-3">
                <div className="citation-box" style={{ marginTop: 0 }}>
                  <strong>Authoritative CRM</strong>
                  <div style={{ marginTop: "0.35rem" }}>
                    <span className={dashboard.integrations.crm_connected ? "badge badge-verified" : "badge badge-detail"}>
                      {dashboard.integrations.crm_connected ? "Connected" : "Unconnected (Pending outbox)"}
                    </span>
                  </div>
                </div>
                <div className="citation-box" style={{ marginTop: 0 }}>
                  <strong>Appointments</strong>
                  <div style={{ marginTop: "0.35rem" }}>
                    <span className={dashboard.integrations.appointments_connected ? "badge badge-verified" : "badge badge-detail"}>
                      {dashboard.integrations.appointments_connected ? "Connected" : "Disabled — use official counter"}
                    </span>
                  </div>
                </div>
                <div className="citation-box" style={{ marginTop: 0 }}>
                  <strong>Document Retrieval</strong>
                  <div style={{ marginTop: "0.35rem" }}>
                    <span className={dashboard.integrations.documents_connected ? "badge badge-verified" : "badge badge-detail"}>
                      {dashboard.integrations.documents_connected ? "Connected" : "Disabled — use official counter"}
                    </span>
                  </div>
                </div>
              </div>
            </section>

            <section className="card">
              <h3 style={{ marginTop: 0, display: "flex", alignItems: "center", gap: "0.45rem" }}>
                <FileText size={18} color="var(--teal-700)" aria-hidden="true" />
                Your Submitted Requests
              </h3>
              {dashboard.cases.length === 0 ? (
                <p>No case submissions recorded under this account.</p>
              ) : (
                dashboard.cases.map((c) => (
                  <article key={c.tracking_reference} className="citation-box">
                    <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: "0.5rem" }}>
                      <strong>
                        {c.official_case_id
                          ? `Official Case ID: ${c.official_case_id}`
                          : `Pending Tracking Ref: ${c.tracking_reference} (Awaiting CRM confirmation)`}
                      </strong>
                      <span className="badge badge-info">{c.public_status}</span>
                    </div>
                    <p style={{ margin: "0.4rem 0" }}>
                      <strong>Next action:</strong> {c.next_action}
                    </p>
                    <small>
                      Pending office: {c.pending_office || "Assigned office"} · Due:{" "}
                      {c.published_due_date?.slice(0, 10) || "TBD"} · Last refresh: {c.last_refresh || "Pending"}
                    </small>
                  </article>
                ))
              )}
            </section>
          </>
        )}
      </main>
      <SiteFooter locale={locale} />
    </div>
  );
}
