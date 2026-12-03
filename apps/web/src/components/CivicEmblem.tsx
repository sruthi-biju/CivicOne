/**
 * Institutional Municipal Civic Seal / Ashoka-inspired Emblem SVG (WCAG decorative or titled).
 */
export function CivicEmblem({ size = 48 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      role="img"
      aria-label="Municipal Civic Seal"
      className="civic-emblem-svg"
    >
      <circle cx="32" cy="32" r="29" stroke="#F59E0B" strokeWidth="2.5" fill="#0B2239" />
      <circle cx="32" cy="32" r="23" stroke="#38BDF8" strokeWidth="1.2" strokeDasharray="3 3" />
      {/* Civic Dome & Pillars */}
      <path d="M18 42H46V45H18V42Z" fill="#F8FAFC" />
      <path d="M21 29H43V31.5H21V29Z" fill="#F59E0B" />
      <path d="M23 32V41M29 32V41M35 32V41M41 32V41" stroke="#E2E8F0" strokeWidth="2.4" strokeLinecap="round" />
      <path d="M22 29C22 22 26.5 18 32 18C37.5 18 42 22 42 29H22Z" fill="#0E7C7B" stroke="#F8FAFC" strokeWidth="1.4" />
      <circle cx="32" cy="14.5" r="2.2" fill="#F59E0B" />
      {/* Dharma Chakra / Wheel motif at center of dome */}
      <circle cx="32" cy="24" r="3" stroke="#F59E0B" strokeWidth="1.2" />
      <circle cx="32" cy="24" r="0.9" fill="#F59E0B" />
    </svg>
  );
}
