import { Suspense } from "react";
import Link from "next/link";
import {
  Activity,
  CheckSquare,
  Headphones,
  Home,
  Lock,
  MessageSquareText,
  ShieldCheck,
} from "lucide-react";
import { DICTIONARIES, type SupportedLocale } from "@/i18n/dictionaries";
import { CivicEmblem } from "@/components/CivicEmblem";
import { GovUtilityBar } from "@/components/GovUtilityBar";
import { LanguageDropdown } from "@/components/LanguageDropdown";

interface PortalHeaderProps {
  locale: SupportedLocale;
  currentPathSuffix?: string;
}

export function PortalHeader({ locale, currentPathSuffix = "" }: PortalHeaderProps) {
  const t = DICTIONARIES[locale];

  return (
    <>
      <a href="#main-content" className="skip-link">
        {t.skipToContent}
      </a>
      <GovUtilityBar />

      <header className="site-header" role="banner">
        <div className="container header-inner">
          <Link href={`/${locale}`} className="site-brand" prefetch>
            <CivicEmblem size={50} />
            <div>
              <h1>{t.siteTitle}</h1>
              <p>{t.siteSubtitle}</p>
            </div>
          </Link>

          <div className="header-actions">
            <Suspense fallback={<span className="lang-dropdown-trigger">{locale.toUpperCase()}</span>}>
              <LanguageDropdown locale={locale} currentPathSuffix={currentPathSuffix} />
            </Suspense>

            {/* Persistent "Speak to staff" action (Page 3) */}
            <Link href={`/${locale}/private?intent=speak_to_staff`} className="staff-cta" prefetch>
              <Headphones size={18} aria-hidden="true" />
              {t.speakToStaff}
            </Link>
          </div>
        </div>

        <nav className="primary-nav" aria-label="Primary navigation">
          <div className="container">
            <ul className="nav-list">
              <li>
                <Link href={`/${locale}`} prefetch>
                  <Home size={16} aria-hidden="true" />
                  {t.navHome}
                </Link>
              </li>
              <li>
                <Link href={`/${locale}/ask`} prefetch>
                  <MessageSquareText size={16} aria-hidden="true" />
                  {t.navAsk}
                </Link>
              </li>
              <li>
                <Link href={`/${locale}/schemes`} prefetch>
                  <CheckSquare size={16} aria-hidden="true" />
                  {t.navSchemes}
                </Link>
              </li>
              <li>
                <Link href={`/${locale}/private`} prefetch>
                  <Lock size={16} aria-hidden="true" />
                  {t.navPrivate}
                </Link>
              </li>
              <li>
                <Link href="/status" prefetch>
                  <Activity size={16} aria-hidden="true" />
                  {t.navStatus}
                </Link>
              </li>
              <li>
                <Link href="/staff" prefetch>
                  <ShieldCheck size={16} aria-hidden="true" />
                  {t.navStaff}
                </Link>
              </li>
            </ul>
          </div>
        </nav>
      </header>
    </>
  );
}
