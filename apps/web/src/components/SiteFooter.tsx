import Link from "next/link";
import { ShieldCheck, Scale, Globe } from "lucide-react";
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
              Public answers cite verified, agency-approved municipal records. Personal casework and documents stay protected inside official departmental systems.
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
              <li><Link href={`/${locale}/private`}>Data Privacy &amp; Erasure Rights</Link></li>
              <li><Link href={`/${locale}#accessibility-statement`}>Accessibility Statement</Link></li>
              <li><Link href={`/${locale}/ask`}>Report an Error / Grievance Redressal</Link></li>
            </ul>
          </div>

          <div>
            <h3 style={{ display: "flex", alignItems: "center", gap: "0.4rem" }}>
              <ShieldCheck size={16} aria-hidden="true" />
              Help &amp; Operations
            </h3>
            <ul>
              <li><Link href="/staff">Municipal Staff Portal</Link></li>
              <li><Link href="/status">Live Service Status</Link></li>
              <li><Link href={`/${locale}/private?intent=speak_to_staff`}>Speak to Staff / Assisted Help</Link></li>
              <li>Verified Public Policy Archive</li>
            </ul>
          </div>
        </div>

        <div className="footer-bottom">
          <span>© 2026 CivicOne · Official Municipal Services Portal</span>
          <span>Languages: English · हिन्दी · മലയാളം</span>
        </div>
      </div>
    </footer>
  );
}
