import Link from "next/link";
import { ShieldCheck, Scale, FileText, Globe } from "lucide-react";
import { DICTIONARIES, type SupportedLocale } from "@/i18n/dictionaries";
import { CivicEmblem } from "@/components/CivicEmblem";

export function SiteFooter({ locale }: { locale: SupportedLocale }) {
  const t = DICTIONARIES[locale];

  return (
    <footer className="site-footer" role="contentinfo">
      <div className="container">
        <div className="footer-grid">
          <div>
            <div style={{ display: "flex", alignItems: "center", gap: "0.7rem", marginBottom: "0.75rem" }}>
              <CivicEmblem size={38} />
              <strong style={{ color: "#ffffff", fontSize: "0.98rem" }}>{t.siteTitle}</strong>
            </div>
            <p style={{ margin: 0 }}>
              Public answers cite cryptographically signed, agency-approved records. Personal casework and documents remain strictly inside authenticated agency systems.
            </p>
          </div>

          <div>
            <h3 style={{ display: "flex", alignItems: "center", gap: "0.4rem" }}>
              <Globe size={16} aria-hidden="true" />
              Citizen Services
            </h3>
            <ul>
              <li><Link href={`/${locale}`}>{t.navHome}</Link></li>
              <li><Link href={`/${locale}/ask`}>{t.navAsk}</Link></li>
              <li><Link href={`/${locale}/schemes`}>{t.navSchemes}</Link></li>
              <li><Link href={`/${locale}/private`}>{t.navPrivate}</Link></li>
              <li><Link href="/status">{t.navStatus}</Link></li>
            </ul>
          </div>

          <div>
            <h3 style={{ display: "flex", alignItems: "center", gap: "0.4rem" }}>
              <Scale size={16} aria-hidden="true" />
              Citizen Charter &amp; Rights
            </h3>
            <ul>
              <li><Link href={`/${locale}#citizen-charter`}>Citizen Service Charter</Link></li>
              <li><Link href={`/${locale}/private`}>DPDP Data Erasure &amp; Retention Notice</Link></li>
              <li><Link href={`/${locale}#accessibility-statement`}>GIGW &amp; WCAG 2.2 AA Accessibility</Link></li>
              <li><Link href={`/${locale}/ask`}>Report Policy Error / Grievance Redressal</Link></li>
            </ul>
          </div>

          <div>
            <h3 style={{ display: "flex", alignItems: "center", gap: "0.4rem" }}>
              <ShieldCheck size={16} aria-hidden="true" />
              Assurance &amp; Operations
            </h3>
            <ul>
              <li><Link href="/staff">Workforce Protected Entry (MFA)</Link></li>
              <li><Link href="/status">Independent Service Status</Link></li>
              <li>Zero-PII Closed-Vocabulary Retrieval</li>
              <li>CERT-In 180-Day Separated ICT Logging</li>
            </ul>
          </div>
        </div>

        <div className="footer-bottom">
          <span style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
            <FileText size={14} aria-hidden="true" />
            Standards Baseline: GIGW · WCAG 2.2 AA · DPDP Rules · CERT-In · NIST GenAI Risk Profile
          </span>
          <span>Languages: English · हिन्दी · മലയാളം</span>
        </div>
      </div>
    </footer>
  );
}
