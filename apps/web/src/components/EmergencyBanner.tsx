import { AlertTriangle, PhoneCall, ShieldAlert } from "lucide-react";
import { DICTIONARIES, type SupportedLocale } from "@/i18n/dictionaries";

export interface EmergencyPayload {
  verified_signed_bundle: boolean;
  bundle_version: string | null;
  valid_until?: string;
  dispatch_disclaimer: string;
  instructions: string[];
  contacts: Array<{ label: string; number: string; hours?: string }>;
}

interface EmergencyBannerProps {
  locale: SupportedLocale;
  emergency: EmergencyPayload | null;
}

/**
 * Server-rendered emergency guidance panel visible WITHOUT JavaScript (Page 3, 8).
 * Never implies automated dispatch.
 */
export function EmergencyBanner({ locale, emergency }: EmergencyBannerProps) {
  const t = DICTIONARIES[locale];
  const contacts = emergency?.contacts ?? [];
  const instructions = emergency?.instructions ?? [];

  return (
    <section className="emergency-banner animate-in" aria-labelledby="emergency-heading" role="region">
      <h2 id="emergency-heading">
        <span className="danger-dot" aria-hidden="true" />
        <AlertTriangle size={18} aria-hidden="true" />
        {t.emergencyHeading}
      </h2>
      <p style={{ margin: "0 0 0.5rem", fontWeight: 600 }}>
        {emergency?.dispatch_disclaimer || t.emergencyNoDispatch}
      </p>
      {emergency?.verified_signed_bundle ? (
        <>
          <ul style={{ margin: "0.4rem 0" }}>
            {instructions.map((line, i) => (
              <li key={i}>{line}</li>
            ))}
          </ul>
          {contacts.length > 0 && (
            <div style={{ display: "flex", flexWrap: "wrap", gap: "0.75rem", marginTop: "0.6rem" }}>
              {contacts.map((c, i) => (
                <span key={i} className="badge badge-staff">
                  <PhoneCall size={13} aria-hidden="true" />
                  {c.label}: {c.number} {c.hours ? `(${c.hours})` : ""}
                </span>
              ))}
            </div>
          )}
          <p style={{ fontSize: "0.78rem", marginTop: "0.55rem", marginBottom: 0, display: "flex", alignItems: "center", gap: "0.35rem" }}>
            <ShieldAlert size={14} aria-hidden="true" />
            Signed bundle: {emergency.bundle_version}
            {emergency.valid_until ? ` · Valid until ${emergency.valid_until}` : ""}
          </p>
        </>
      ) : (
        <p style={{ margin: 0 }}>{t.emergencyUnconfigured}</p>
      )}
    </section>
  );
}
