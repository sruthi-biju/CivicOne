import Link from "next/link";
import { ChevronRight, MessageSquareText } from "lucide-react";
import { PortalHeader } from "@/components/PortalHeader";
import { ConversationWorkbench } from "@/components/ConversationWorkbench";
import { SiteFooter } from "@/components/SiteFooter";
import { DICTIONARIES, normalizeLocale } from "@/i18n/dictionaries";

export default async function AskPage({
  params,
  searchParams,
}: {
  params: Promise<{ locale: string }>;
  searchParams: Promise<{ service?: string; topic?: string }>;
}) {
  const { locale: rawLocale } = await params;
  const { service, topic } = await searchParams;
  const locale = normalizeLocale(rawLocale);
  const t = DICTIONARIES[locale];

  return (
    <div lang={locale}>
      <PortalHeader locale={locale} currentPathSuffix="ask" />
      <main id="main-content" className="container" style={{ paddingTop: "0.75rem" }}>
        <nav aria-label="Breadcrumb" className="breadcrumb">
          <Link href={`/${locale}`}>{t.navHome}</Link>
          <ChevronRight size={14} aria-hidden="true" />
          <span aria-current="page">{t.navAsk}</span>
        </nav>

        <h2 style={{ marginTop: "0.25rem", display: "flex", alignItems: "center", gap: "0.5rem" }}>
          <MessageSquareText size={24} color="var(--teal-700)" aria-hidden="true" />
          {t.askTitle}
        </h2>
        <p style={{ color: "var(--slate-700)" }}>{t.askSubtitle}</p>

        <ConversationWorkbench
          locale={locale}
          initialService={service || ""}
          initialTopic={topic || ""}
        />
      </main>
      <SiteFooter locale={locale} />
    </div>
  );
}
