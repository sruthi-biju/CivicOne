"use client";

import { useState } from "react";
import Link from "next/link";
import {
  Activity,
  BarChart3,
  BookOpenCheck,
  Clock,
  Headphones,
  Home,
  Lock,
  ServerCog,
  ShieldCheck,
} from "lucide-react";
import { CivicEmblem } from "@/components/CivicEmblem";
import { GovUtilityBar } from "@/components/GovUtilityBar";
import { SiteFooter } from "@/components/SiteFooter";
import { apiFetch } from "@/lib/api";

type WorkspaceTab = "frontline" | "manager" | "knowledge" | "it_ops";

export default function StaffWorkspacePage() {
  const [activeTab, setActiveTab] = useState<WorkspaceTab>("frontline");
  const [payload, setPayload] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [latencyMs, setLatencyMs] = useState<number | null>(null);

  async function loadTab(tab: WorkspaceTab) {
    setActiveTab(tab);
    setLoading(true);
    setError(null);
    const endpointMap: Record<WorkspaceTab, string> = {
      frontline: "/api/v1/staff/frontline/queue",
      manager: "/api/v1/staff/manager/overview",
      knowledge: "/api/v1/publishing/inbox",
      it_ops: "/api/v1/ops/dashboard",
    };
    const res = await apiFetch<Record<string, unknown>>(endpointMap[tab]);
    setLoading(false);
    setLatencyMs(res.durationMs);
    if (!res.ok) {
      setPayload(null);
      setError(res.error || "Workforce authentication with MFA and role authorization is required.");
    } else {
      setPayload(res.data || {});
    }
  }

  const tabs: Array<{ id: WorkspaceTab; label: string; icon: typeof Headphones; desc: string }> = [
    {
      id: "frontline",
      label: "Frontline Queue & Agent Assist",
      icon: Headphones,
      desc: "Priority-ordered queue with optimistic locking and 3-panel verified agent assist.",
    },
    {
      id: "manager",
      label: "Department Manager Oversight",
      icon: BarChart3,
      desc: "Backlog, escalations, and disputed closures with small-group disclosure suppression (k<5).",
    },
    {
      id: "knowledge",
      label: "Knowledge Owner Inbox",
      icon: BookOpenCheck,
      desc: "Version diffs, public excerpt previews, two-person approval, and withdrawal tracing.",
    },
    {
      id: "it_ops",
      label: "IT Operations & Kill Switches",
      icon: ServerCog,
      desc: "Latency/cost monitoring, scoped suspensions, and rollback — zero routine case access.",
    },
  ];

  return (
    <div>
      <GovUtilityBar />
      <header className="site-header" role="banner">
        <div className="container header-inner">
          <div className="site-brand">
            <CivicEmblem size={46} />
            <div>
              <h1>CivicOne Staff Operations</h1>
              <p>Protected workforce boundary · MFA &amp; phishing-resistant auth required for privileged roles</p>
            </div>
          </div>
          <div className="header-actions">
            <Link href="/en" className="lang-link" prefetch>
              <Home size={15} style={{ marginRight: "0.35rem" }} aria-hidden="true" />
              Public Portal
            </Link>
            <Link href="/status" className="lang-link" prefetch>
              <Activity size={15} style={{ marginRight: "0.35rem" }} aria-hidden="true" />
              Service Status
            </Link>
          </div>
        </div>
      </header>

      <main id="main-content" className="container animate-in" style={{ paddingTop: "1.25rem" }}>
        <div className="grid-4" style={{ marginBottom: "1.25rem" }}>
          {tabs.map((tab) => {
            const Icon = tab.icon;
            const isActive = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                className="card card-interactive"
                style={{
                  textAlign: "left",
                  cursor: "pointer",
                  marginBottom: 0,
                  borderColor: isActive ? "var(--teal-700)" : undefined,
                  borderWidth: isActive ? "2px" : "1px",
                }}
                onClick={() => void loadTab(tab.id)}
              >
                <span className="icon-circle" style={{ marginBottom: "0.6rem" }}>
                  <Icon size={20} aria-hidden="true" />
                </span>
                <strong style={{ display: "block", marginBottom: "0.3rem", fontSize: "0.95rem" }}>
                  {tab.label}
                </strong>
                <small style={{ color: "var(--slate-700)" }}>{tab.desc}</small>
              </button>
            );
          })}
        </div>

        <section className="card">
          <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: "0.5rem", alignItems: "center" }}>
            <h2 style={{ margin: 0, display: "flex", alignItems: "center", gap: "0.45rem", fontSize: "1.1rem" }}>
              <ShieldCheck size={20} color="var(--teal-700)" aria-hidden="true" />
              Role Separation &amp; Audit Invariants
            </h2>
            {latencyMs !== null && (
              <span className="badge badge-info">
                <Clock size={13} aria-hidden="true" />
                {latencyMs} ms
              </span>
            )}
          </div>
          <p style={{ marginBottom: 0, marginTop: "0.5rem", color: "var(--slate-700)" }}>
            Every access decision, publication, privilege change, and case transition is appended to a tamper-evident hash chain. Infrastructure access (`IT_OPS`) confers <strong>zero routine case-reading permission</strong>.
          </p>
        </section>

        {loading && <div className="skeleton skeleton-card" aria-busy="true" />}

        {error && (
          <div className="error-summary animate-in" role="alert">
            <strong style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
              <Lock size={16} aria-hidden="true" /> Access Restricted:
            </strong>{" "}
            {error}
          </div>
        )}

        {payload && (
          <section className="card animate-in">
            <h3 style={{ marginTop: 0 }}>Authorized Workspace Payload ({activeTab})</h3>
            <pre style={{ overflowX: "auto", background: "var(--slate-100)", padding: "1rem", borderRadius: "8px" }}>
              {JSON.stringify(payload, null, 2)}
            </pre>
          </section>
        )}
      </main>
      <SiteFooter locale="en" />
    </div>
  );
}
