import Link from "next/link";
import {
  ArrowRight,
  Building2,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  FileCheck2,
  Globe,
  HardHat,
  HeartHandshake,
  HelpCircle,
  Lock,
  MessageSquareText,
  Scale,
  Search,
  ShieldCheck,
} from "lucide-react";
import { PortalHeader } from "@/components/PortalHeader";
import { EmergencyBanner, type EmergencyPayload } from "@/components/EmergencyBanner";
import { PausableNotices, type PublicNoticeItem } from "@/components/PausableNotices";
import { SiteFooter } from "@/components/SiteFooter";
import { DICTIONARIES, normalizeLocale } from "@/i18n/dictionaries";
import { serverApiFetch } from "@/lib/api";

interface DirectoryResponse {
  locale: string;
  services: Array<{
    service_code: string;
    department_code: string;
    name: string;
    description: string;
    requires_authentication: boolean;
    official_alternative: Record<string, string | null>;
    topics: Array<{ topic_code: string; label: string }>;
  }>;
  notices: PublicNoticeItem[];
}

interface StatusSummary {
  status: string;
  active_policy_release: string | null;
  municipality_code: string;
}

export default async function PublicHomePage({
  params,
  searchParams,
}: {
  params: Promise<{ locale: string }>;
  searchParams: Promise<{ q?: string }>;
}) {
  const { locale: rawLocale } = await params;
  const { q } = await searchParams;
  const locale = normalizeLocale(rawLocale);
  const t = DICTIONARIES[locale];

  const qParam = q ? `&q=${encodeURIComponent(q)}` : "";
  // Bounded parallel SSR fetches (max 1000ms) prevent slow page hangs
  const [directory, emergency, statusData] = await Promise.all([
    serverApiFetch<DirectoryResponse>(`/api/v1/public/directory?locale=${locale}${qParam}`, 1000),
    serverApiFetch<EmergencyPayload>(`/api/v1/public/emergency?locale=${locale}`, 1000),
    serverApiFetch<StatusSummary>("/api/v1/status", 1000),
  ]);

  const deptHubs = [
    {
      code: "HOUSING",
      title: "Housing & Urban Welfare",
      desc: "Affordable housing eligibility rules, allotment guidance, subsidy conditions, and ward office verification.",
      img: "/images/service-housing.jpg",
      alt: "Modern sustainable Indian urban community housing apartments with solar panels and green courtyard",
      icon: Building2,
      href: `/${locale}/ask?service=HOUSING`,
    },
    {
      code: "PERMITS",
      title: "Building Permits & Licensing",
      desc: "Official residential & commercial permit fee schedules, submission checklists, timelines, and zoning rules.",
      img: "/images/service-permits.jpg",
      alt: "Municipal urban planning blueprints, zoning map, compass, and tablet on a bright review desk",
      icon: HardHat,
      href: `/${locale}/ask?service=PERMITS`,
    },
    {
      code: "SOCIAL",
      title: "Social Services & Citizen Welfare",
      desc: "Pensions, community support schemes, disability & senior citizen assistance, and assisted desk referrals.",
      img: "/images/service-social.jpg",
      alt: "Diverse Indian citizens including seniors, families, and a wheelchair user at a sunlit accessible civic helpdesk",
      icon: HeartHandshake,
      href: `/${locale}/ask?service=SOCIAL`,
    },
  ];

  return (
    <div lang={locale}>
      <PortalHeader locale={locale} />

      <main id="main-content" className="container" style={{ paddingTop: "0.5rem" }}>
        {/* Flagship Civic Hero Banner with Bespoke Architecture Image */}
        <section className="civic-hero animate-in" aria-labelledby="hero-title">
          <div className="hero-content">
            <div className="hero-eyebrow">
              <span className="live-dot" aria-hidden="true" />
              <span>
                {statusData?.status === "operational"
                  ? "Verified Civic Portal · Operational"
                  : "Official Municipal Services Portal"}
              </span>
            </div>

            <h2 id="hero-title" className="hero-title">
              {t.siteTitle}
            </h2>
            <p className="hero-subtitle">{t.howItWorksBody}</p>

            <div style={{ display: "flex", flexWrap: "wrap", gap: "0.75rem" }}>
              <Link href={`/${locale}/ask`} className="btn btn-hero-light" prefetch>
                <MessageSquareText size={18} aria-hidden="true" />
                {t.navAsk}
                <ArrowRight size={16} aria-hidden="true" />
              </Link>
              <Link href={`/${locale}/schemes`} className="btn btn-hero-outline" prefetch>
                <ClipboardCheck size={18} aria-hidden="true" />
                {t.navSchemes}
              </Link>
              <Link href={`/${locale}/private`} className="btn btn-hero-outline" prefetch>
                <Lock size={18} aria-hidden="true" />
                {t.navPrivate}
              </Link>
            </div>
          </div>

          <div className="hero-image-pane">
            <img
              src="/images/hero-civic-hall.jpg"
              alt="Modern sandstone-and-glass Indian municipal civic service center with accessible entrance ramp in morning sunlight"
              width={800}
              height={450}
              loading="eager"
            />
            <div className="hero-image-caption">
              <ShieldCheck size={14} aria-hidden="true" />
              {statusData?.active_policy_release
                ? `Policy Release: ${statusData.active_policy_release}`
                : "Verified Municipal Service Center"}
            </div>
          </div>
        </section>

        {/* 4-Pillar Trust & Governance Assurance Strip */}
        <section className="trust-strip animate-in stagger-1" aria-label="Service governance guarantees">
          <div className="trust-pill">
            <span className="icon-circle"><FileCheck2 size={20} aria-hidden="true" /></span>
            <div>
              <strong style={{ display: "block", fontSize: "0.9rem" }}>Signed Official Records</strong>
              <small style={{ color: "var(--slate-500)" }}>Every answer cites exact approved excerpts</small>
            </div>
          </div>
          <div className="trust-pill">
            <span className="icon-circle"><Lock size={20} aria-hidden="true" /></span>
            <div>
              <strong style={{ display: "block", fontSize: "0.9rem" }}>Private &amp; Anonymous</strong>
              <small style={{ color: "var(--slate-500)" }}>Personal details stay out of public search</small>
            </div>
          </div>
          <div className="trust-pill">
            <span className="icon-circle"><Globe size={20} aria-hidden="true" /></span>
            <div>
              <strong style={{ display: "block", fontSize: "0.9rem" }}>Trilingual Parity</strong>
              <small style={{ color: "var(--slate-500)" }}>English, हिन्दी &amp; മലയാളം support</small>
            </div>
          </div>
          <div className="trust-pill">
            <span className="icon-circle"><CheckCircle2 size={20} aria-hidden="true" /></span>
            <div>
              <strong style={{ display: "block", fontSize: "0.9rem" }}>Accessible for All</strong>
              <small style={{ color: "var(--slate-500)" }}>Built for slow connections &amp; assistive tools</small>
            </div>
          </div>
        </section>

        {/* Server-rendered Emergency Guidance (visible WITHOUT JavaScript) */}
        <EmergencyBanner locale={locale} emergency={emergency} />

        {/* Live Pausable Government Notices Ticker */}
        {directory && <PausableNotices locale={locale} notices={directory.notices} />}

        {/* 3 Visual Municipal Department Hubs */}
        <section aria-labelledby="dept-hubs-heading" className="animate-in stagger-2" style={{ marginBottom: "1.75rem" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", flexWrap: "wrap", gap: "0.5rem", marginBottom: "1rem" }}>
            <h2 id="dept-hubs-heading" style={{ margin: 0, display: "flex", alignItems: "center", gap: "0.5rem" }}>
              <Building2 size={22} color="var(--teal-700)" aria-hidden="true" />
              Municipal Service Hubs
            </h2>
            <Link href={`/${locale}/schemes`} style={{ color: "var(--teal-700)", fontWeight: 700, textDecoration: "none", display: "inline-flex", alignItems: "center", gap: "0.3rem" }}>
              Check eligibility across schemes <ArrowRight size={15} aria-hidden="true" />
            </Link>
          </div>

          <div className="grid-3">
            {deptHubs.map((hub) => {
              const Icon = hub.icon;
              return (
                <article key={hub.code} className="dept-card">
                  <div className="dept-card-img-wrap">
                    <img src={hub.img} alt={hub.alt} width={640} height={360} loading="lazy" />
                    <span className="dept-card-badge">
                      <Icon size={13} aria-hidden="true" />
                      {hub.code}
                    </span>
                  </div>
                  <div className="dept-card-body">
                    <h3 style={{ margin: "0 0 0.45rem", fontSize: "1.1rem" }}>{hub.title}</h3>
                    <p style={{ margin: "0 0 1rem", fontSize: "0.92rem", color: "var(--slate-700)", flex: 1 }}>
                      {hub.desc}
                    </p>
                    <Link href={hub.href} className="btn btn-secondary" style={{ width: "100%" }} prefetch>
                      Explore {hub.code.toLowerCase()} guidance
                      <ArrowRight size={15} aria-hidden="true" />
                    </Link>
                  </div>
                </article>
              );
            })}
          </div>
        </section>

        {/* Server-Rendered Searchable Official Service Directory */}
        <section className="card animate-in stagger-3" aria-labelledby="directory-heading">
          <h2 id="directory-heading" style={{ marginTop: 0, display: "flex", alignItems: "center", gap: "0.5rem" }}>
            <Search size={20} color="var(--teal-700)" aria-hidden="true" />
            {t.directoryTitle}
          </h2>

          <form
            method="GET"
            action={`/${locale}`}
            role="search"
            style={{ display: "flex", gap: "0.5rem", marginBottom: "1.25rem", flexWrap: "wrap" }}
          >
            <label htmlFor="directory-search" className="sr-only">
              {t.searchPlaceholder}
            </label>
            <input
              id="directory-search"
              name="q"
              type="search"
              defaultValue={q || ""}
              placeholder={t.searchPlaceholder}
              style={{
                flex: "1 1 280px",
                minHeight: "44px",
                padding: "0.55rem 0.85rem",
                borderRadius: "8px",
                border: "1.5px solid #94a3b8",
                fontSize: "0.98rem",
              }}
            />
            <button type="submit" className="btn btn-primary">
              <Search size={16} aria-hidden="true" />
              {t.searchButton}
            </button>
          </form>

          {!directory || directory.services.length === 0 ? (
            <div className="citation-box" style={{ marginTop: 0 }}>
              <strong>Registry Status:</strong> {t.directoryEmpty}
            </div>
          ) : (
            <div className="grid-2">
              {directory.services.map((svc) => (
                <article key={svc.service_code} className="card card-interactive" style={{ marginBottom: 0 }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "start", gap: "0.5rem" }}>
                    <h3 style={{ margin: 0 }}>{svc.name}</h3>
                    <span className="badge badge-info">{svc.department_code}</span>
                  </div>
                  <p>{svc.description}</p>
                  {svc.topics.length > 0 && (
                    <div style={{ marginBottom: "0.75rem" }}>
                      <strong>Approved topics:</strong>
                      <ul style={{ margin: "0.35rem 0 0", paddingLeft: "1.2rem" }}>
                        {svc.topics.map((tp) => (
                          <li key={tp.topic_code}>
                            <Link href={`/${locale}/ask?service=${svc.service_code}&topic=${tp.topic_code}`}>
                              {tp.label}
                            </Link>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                  <div style={{ fontSize: "0.86rem", color: "var(--slate-700)" }}>
                    Official alternative:{" "}
                    {svc.official_alternative?.[`label_${locale}`] ||
                      svc.official_alternative?.label_en ||
                      "Municipal service counter"}
                  </div>
                </article>
              ))}
            </div>
          )}
        </section>

        {/* How Official Verification Works — 4-Step Visual Stepper */}
        <section id="citizen-charter" className="card animate-in stagger-4" aria-labelledby="charter-heading">
          <h2 id="charter-heading" style={{ marginTop: 0, display: "flex", alignItems: "center", gap: "0.5rem" }}>
            <Scale size={20} color="var(--teal-700)" aria-hidden="true" />
            Citizen Service Charter &amp; Order of Decisions
          </h2>
          <p style={{ marginTop: 0, color: "var(--slate-700)" }}>
            This platform never lets an AI model make official municipal decisions. Every inquiry follows a strict, auditable four-step governance chain:
          </p>
          <div className="stepper">
            <div className="step-node active">
              <span className="step-num">1</span>
              <strong>Urgent &amp; Safety First</strong>
              <small>Immediate offline signed emergency instructions without login or generation.</small>
            </div>
            <div className="step-node">
              <span className="step-num">2</span>
              <strong>Private Topic Routing</strong>
              <small>Your text stays private; only approved service topics enter public policy search.</small>
            </div>
            <div className="step-node">
              <span className="step-num">3</span>
              <strong>Verified Evidence Check</strong>
              <small>Agency-reviewed answer cards and signed policy excerpts verified against official sources.</small>
            </div>
            <div className="step-node">
              <span className="step-num">4</span>
              <strong>Direct Staff &amp; Appeal Route</strong>
              <small>Uncertain or personal cases transfer securely to staffed queues with SLA clocks.</small>
            </div>
          </div>
        </section>

        {/* Official Government FAQ Accordion (Works natively without JavaScript!) */}
        <section id="accessibility-statement" className="card" aria-labelledby="faq-heading">
          <h2 id="faq-heading" style={{ marginTop: 0, display: "flex", alignItems: "center", gap: "0.5rem" }}>
            <HelpCircle size={20} color="var(--teal-700)" aria-hidden="true" />
            Frequently Asked Civic Questions
          </h2>

          <details className="gov-faq">
            <summary>
              <span>Can I use public guidance without creating an account?</span>
              <Clock size={16} aria-hidden="true" />
            </summary>
            <p style={{ marginBottom: 0 }}>
              Yes. Public municipal rules, fee schedules, notices, and emergency instructions are completely anonymous. Sign-in is only required when viewing personal case records, uploading documents, or submitting a formal request.
            </p>
          </details>

          <details className="gov-faq">
            <summary>
              <span>How is my personal data protected?</span>
              <Lock size={16} aria-hidden="true" />
            </summary>
            <p style={{ marginBottom: 0 }}>
              Personal details never enter public search, embeddings, caches, or analytics. Signed-in residents can enable Shared-Device Mode on public computers and execute tracked erasure jobs with transparent receipts of what was removed versus retained under statutory public-records laws.
            </p>
          </details>

          <details className="gov-faq">
            <summary>
              <span>What happens if an online departmental integration is offline?</span>
              <ShieldCheck size={16} aria-hidden="true" />
            </summary>
            <p style={{ marginBottom: 0 }}>
              Unconnected or offline services never display synthetic data. Each unavailable feature clearly states its status and displays the registered official municipal counter or helpline alternative.
            </p>
          </details>
        </section>
      </main>

      <SiteFooter locale={locale} />
    </div>
  );
}
