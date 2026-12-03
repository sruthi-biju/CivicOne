# Governance, Compliance & Pre-Procurement Sign-Off Register

Working Jurisdiction Baseline: **India (`IN`)** — Municipality to confirm final legal instruments, hosting regions, and accountable officers prior to live citizen traffic (Specification Page 15).

## 1. Accountable Ownership Matrix (Page 2)

| Governance Area | Accountable Role | Mandatory Sign-Off Before Go-Live | Status |
|---|---|---|---|
| Residual Service Risk | Named Service Owner | Written acceptance of release gates | Pending agency sign-off |
| Policy & Routing Certification | Department Owners (Housing, Permits, Social Services) | Certified taxonomy, service directory, and SLA calendars | Pending agency sign-off |
| Data Flows & Retention | Privacy Lead | Signed data-flow catalog (identity links, drafts, attachments, case records) | Pending agency sign-off |
| Availability & Incident Response | IT Operations Lead | Verified backup recovery + tombstone replay rehearsal | Pending agency sign-off |
| Queue Coverage & Corrections | Frontline Leads | Staffing roster, interpreter coverage, escalation SLA | Pending agency sign-off |

## 2. Regulatory & Standards Compliance Checklist (Page 15)

- **MeitY · DPDP Rules and Timeline**
  - Confirm lawful authority for each personal data purpose, children's data rules, grievance officer details, correction/erasure workflows, and statutory exemptions.
  - Enforce tracked erasure (`POST /api/v1/private/deletions`), legal hold review dates, and restore tombstone replay (`cli.py replay-deletions`).
- **CERT-In · Directions**
  - Confirm reporting contacts and 6-hour incident notification playbook for covered cyber incidents.
  - Verify `cert_in_ict_logs` rolling 180-day retention securely hosted inside India, strictly separated from citizen chat/case bodies.
- **GIGW & W3C WCAG 2.2 AA**
  - Engineering target implemented: keyboard navigation, visible high-contrast focus, ARIA live regions, accessible error summaries, 44px hit targets, server-rendered forms & emergency banner without JavaScript, trilingual (`en`, `hi`, `ml`) parity.
  - Complete independent accessibility & native-speaker testing across English, Hindi, and Malayalam before public launch.
- **NIST · GenAI Risk Profile**
  - Zero-PII closed-vocabulary firewall enforced before retrieval/embeddings/generation.
  - Deterministic claim validation blocks unsupported numbers, dates, negations, and non-official links before display.
  - Independent AI generation kill-switch (`feature:ai_generation`) verified under load and failure drills.

## 3. Staged Rollout Sequence (Page 14)

1. Register official sources, Ed25519 signing keys, service directory, and RBAC/IdP permissions.
2. Validate external adapters (`CRM`, `Appointments`, `Documents`, `Knowledge Feed`) with approved test records and zero live side effects.
3. Run staff-only parallel review across Frontline, Manager, Knowledge Owner, and IT Ops workspaces.
4. Release approved anonymous public guidance topics department by department.
5. Enable authenticated casework actions only after CRM idempotency/reconciliation and frontline staffing are proven.
6. Expand language by language (`en` -> `hi` -> `ml`) with native-speaker sign-off at each stage.
