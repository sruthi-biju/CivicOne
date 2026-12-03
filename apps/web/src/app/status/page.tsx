import Link from "next/link";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Home,
  PlugZap,
  ShieldCheck,
} from "lucide-react";
import { CivicEmblem } from "@/components/CivicEmblem";
import { GovUtilityBar } from "@/components/GovUtilityBar";
import { SiteFooter } from "@/components/SiteFooter";
import { serverApiFetch } from "@/lib/api";

interface PublicStatusPayload {
  status: string;
  timestamp: string;
  jurisdiction_country: string;
  municipality_code: string;
  active_policy_release: string | null;
  active_suspensions: Array<{ control_key: string; reason: string | null }>;
  integrations: Record<string, boolean>;
}

export default async function IndependentStatusPage() {
  const statusData = await serverApiFetch<PublicStatusPayload>("/api/v1/status", 1000);

  return (
    <div>
      <GovUtilityBar />
      <header className="site-header" role="banner">
        <div className="container header-inner">
          <div className="site-brand">
            <CivicEmblem size={46} />
            <div>
              <h1>CivicOne Service Status</h1>
              <p>Live dependency health, active signed policy release, and official fallback notices</p>
            </div>
          </div>
          <Link href="/en" className="lang-link" prefetch>
            <Home size={15} style={{ marginRight: "0.35rem" }} aria-hidden="true" />
            Return to Service Directory
          </Link>
        </div>
      </header>

      <main id="main-content" className="container animate-in" style={{ paddingTop: "1.25rem" }}>
        {!statusData ? (
          <section className="emergency-banner" role="alert">
            <h2>
              <span className="danger-dot" aria-hidden="true" />
              <AlertTriangle size={18} aria-hidden="true" />
              Main API Currently Unreachable
            </h2>
            <p style={{ marginBottom: 0 }}>
              Online inquiry services are temporarily unavailable. Emergency instructions and municipal in-person service desks remain available through official offline channels.
            </p>
          </section>
        ) : (
          <>
            <section className="card">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.75rem" }}>
                <h2 style={{ margin: 0, display: "flex", alignItems: "center", gap: "0.5rem" }}>
                  <Activity size={22} color="var(--teal-700)" aria-hidden="true" />
                  Overall Platform Status
                </h2>
                <span className={statusData.status === "operational" ? "badge badge-verified" : "badge badge-staff"}>
                  {statusData.status === "operational" ? (
                    <span className="live-dot" aria-hidden="true" />
                  ) : (
                    <span className="danger-dot" aria-hidden="true" />
                  )}
                  {statusData.status.toUpperCase()}
                </span>
              </div>
              <p style={{ marginTop: "0.75rem" }}>
                <strong>Active Signed Policy Release:</strong>{" "}
                {statusData.active_policy_release || "None published yet"} · <strong>Municipality:</strong>{" "}
                {statusData.municipality_code} ({statusData.jurisdiction_country})
              </p>
              <small style={{ color: "var(--slate-500)" }}>Checked at: {statusData.timestamp}</small>
            </section>

            {statusData.active_suspensions.length > 0 && (
              <section className="alert-warning">
                <h3 style={{ marginTop: 0 }}>Active Scoped Suspensions</h3>
                <ul style={{ marginBottom: 0 }}>
                  {statusData.active_suspensions.map((s) => (
                    <li key={s.control_key}>
                      <strong>{s.control_key}:</strong> {s.reason}
                    </li>
                  ))}
                </ul>
              </section>
            )}

            <section className="card">
              <h3 style={{ marginTop: 0, display: "flex", alignItems: "center", gap: "0.5rem" }}>
                <PlugZap size={20} color="var(--teal-700)" aria-hidden="true" />
                Authoritative Adapter Connection Registry
              </h3>
              <div className="grid-3">
                {Object.entries(statusData.integrations).map(([key, connected]) => (
                  <div key={key} className="citation-box" style={{ marginTop: 0 }}>
                    <strong style={{ textTransform: "capitalize", display: "block", marginBottom: "0.4rem" }}>
                      {key.replace(/_/g, " ")}
                    </strong>
                    <span className={connected ? "badge badge-verified" : "badge badge-detail"}>
                      {connected ? (
                        <CheckCircle2 size={13} aria-hidden="true" />
                      ) : (
                        <ShieldCheck size={13} aria-hidden="true" />
                      )}
                      {connected ? "Connected" : "Disabled / Official Alternative"}
                    </span>
                  </div>
                ))}
              </div>
            </section>
          </>
        )}
      </main>
      <SiteFooter locale="en" />
    </div>
  );
}
