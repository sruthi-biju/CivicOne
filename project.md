# CivicOne — Complete Project Guide (Layman & Technical)

> **CivicOne** is a municipal public service citizen inquiry and casework platform covering **housing, building permits, and social services** across **English (`en`)**, **Hindi (`hi`)**, and **Malayalam (`ml`)**.
>
> This document explains how CivicOne works twice:
> 1. **[Part 1: Plain-English (Layman) Guide](#part-1-plain-english-layman-guide)** — For residents, policymakers, department leads, and non-technical stakeholders.
> 2. **[Part 2: Technical Architecture & Engineering Reference](#part-2-technical-architecture--engineering-reference)** — For software engineers, security architects, DevOps, and auditors.

---

# Part 1: Plain-English (Layman) Guide

## What is CivicOne?
Imagine walking into a large city hall where Housing, Building Permits, and Social Welfare are in three different buildings, every office has thick rulebooks, and notices change every month. **CivicOne** brings all of those services into one clean, fast, accessible online front door—available in English, Hindi, and Malayalam—while keeping every department legally in charge of its own official decisions and personal records.

## Five Core Promises CivicOne Makes
1. **No AI guesses official rules**: A language model never decides whether you qualify for a house, a permit, or a pension. CivicOne always checks emergency instructions, agency-reviewed answer cards, deterministic rules, and signed official documents first. If something cannot be verified, it says what is missing and connects you to a human staff member.
2. **Your personal details never enter public search ("The Sealed Code Slip")**: Suppose you type, *"Hi, I'm Meera at 12 MG Road, what is the fee for a residential building permit?"* Inside a private reception room, CivicOne reads your question and writes **only an anonymous code slip**—for example, `Service: PERMITS, Topic: BUILDING_FEE, Language: EN`—and slides only that slip under the door to the public rulebook library. Your name, address, phone number, and raw sentence never reach the search engine, AI model, or analytics.
3. **Anonymous public help, private personal casework**: You can browse services, read notices, view emergency helplines (even with JavaScript turned off), and chat with the CivicOne Policy Agent **without creating an account**. You only sign in when you want to check your personal application, upload documents, or submit a formal request to a municipal department.
4. **No fake data or pretend connections**: If a city's CRM, appointment booking desk, or login server is not connected yet, CivicOne **never invents fake appointments or dummy case numbers**. It honestly shows the service as disabled and points you to the official municipal counter or helpline.
5. **Every answer is traceable and recallable**: Every policy answer shows the exact source document, version, issuing office, and effective date. If a city council withdraws a rule because it had a mistake, CivicOne blocks that rule immediately, finds every answer ID served during the mistake window, and flags reopened resident chats so nobody follows outdated advice.

## How a Citizen Uses CivicOne (Step-by-Step)
1. **Arrive at the Portal**: Pick **English, Hindi, or Malayalam** from the language dropdown, adjust text size (`A- / A / A+`), or toggle **Dark Mode** for comfortable reading. Emergency instructions appear immediately at the top—even on slow phones or with JavaScript disabled.
2. **Chat Naturally with the CivicOne Policy Agent**: Open **Ask a Question** and chat across multiple turns (for example, ask about building permits, then follow up with *"What about the fees and deadlines?"*). CivicOne remembers the active topic and ward/jurisdiction throughout your session without ever leaking your private words into public search.
3. **Check Scheme Eligibility Privately**: In **Scheme Eligibility**, choose your ward manually and enter only required criteria (such as annual income or years of residency). CivicOne's private calculator checks official rules, clearly shows how many criteria you met versus which details are still missing, flags mandatory exclusions, and explains your right to appeal.
4. **Continue into Secure Casework**: When you need staff help or want to file a request, CivicOne creates a **one-use transfer ticket** carrying only your chosen service and approved public context into your signed-in **Personal Dashboard**. You review and edit your draft before clicking submit. On public/library computers, you can switch on **Shared-Device Mode** so nothing is saved or cached in the browser.
5. **Track & Control Your Data**: Your Personal Dashboard clearly separates a temporary tracking number (*waiting for CRM confirmation*) from an official Case ID (*confirmed by the city CRM*). Under DPDP privacy rules, you can request deletion of saved chats and drafts and receive a clear receipt showing what was erased versus what official legal case records must stay retained.

## How Municipal Staff Use CivicOne (Four Separated Workspaces)
CivicOne separates staff powers so no single person can accidentally misuse data or publish unverified law:
- **Frontline Agents**: Work from a priority queue ordered by urgency, approaching SLA deadline, and wait time. Their screen shows three separate panels—*Citizen-Approved Context*, *Verified Policy Excerpts*, and *Live Case Facts*—and prevents two agents from overwriting each other's edits at the same time.
- **Department Managers**: Monitor backlog age, overdue cases, language gaps, and transfer loops. Small counts (fewer than 5 cases) are automatically hidden to protect citizen privacy.
- **Knowledge Owners**: Upload official PDFs, spreadsheets, and circulars. CivicOne automatically flags hidden Excel sheets, comments, scripts, or unredacted personal details. A second, independent reviewer must approve policy changes before CivicOne signs and publishes them.
- **IT Operations**: Monitor response speed, system health, queue depth, and costs—and can pause AI generation or roll back a policy release during an incident. Crucially, **IT Operations has zero routine permission to read citizens' private cases**.

---

# Part 2: Technical Architecture & Engineering Reference

## High-Level System Architecture

```mermaid
flowchart TB
    subgraph Client["Accessible Web Client (Next.js 15 App Router + TypeScript)"]
        PubUI["Public Portal & Multi-Turn Chat Agent<br/>(EN / HI / ML, Dark Mode, No-JS Emergency)"]
        PrivUI["Personal Dashboard & Scheme Finder<br/>(no-store headers, Shared-Device Mode)"]
        StaffUI["Protected Staff Workspaces<br/>(Frontline / Manager / Knowledge / IT Ops)"]
        StatusUI["Independent Status Page (/status)"]
    end

    subgraph Gateway["FastAPI Entry Layer (services/api/app/main.py)"]
        MW["Random X-Trace-Id · Payload Size Guard · Adaptive Rate Limiter<br/>CSRF Double-Submit · Zero-Body CERT-In 180-Day ICT Logs"]
    end

    subgraph PrivateBoundary["Private Agency Boundary"]
        Intake["Private Intake Classifier<br/>(Multi-Turn Context Retention +<br/>Closed-Vocabulary JSON Schema Firewall)"]
        Rules["Deterministic Eligibility Rules Engine<br/>& Private Ward Resolver"]
        Casework["Casework Service<br/>(One-Use Handoff, Frozen Drafts,<br/>Idempotent POST /cases, Webhooks)"]
        Audit["Hash-Chained Access Audit Log &<br/>Separated Private Case Audit Log"]
    end

    subgraph PublicBoundary["Read-Only Public Answer Service (Zero CRM Credentials)"]
        Urgent["Ed25519-Signed Offline Emergency Bundle"]
        Fast["Fast Route: Exact Reviewed Answer Cards<br/>(Withdrawal-Checked)"]
        Hybrid["Evidence Route: Pre-Filtered Hybrid Search<br/>(FTS5/tsvector + Vector RRF + Parent Clauses)"]
        ClaimVal["Optional Provider-Agnostic LLM<br/>+ Deterministic Claim & Domain Validator"]
    end

    subgraph Workers["Isolated Background Workers (services/workers/)"]
        PubW["publishing_worker.py<br/>(Scheduled Signed Manifests)"]
        OutboxW["outbox_worker.py<br/>(CRM Delivery & Timeout Reconciliation)"]
        AttW["attachment_worker.py<br/>(Quarantine, Magic-Bytes, EXIF/PDF Strip)"]
        DelW["deletion_worker.py<br/>(Erasure, Legal Holds, Tombstone Replay)"]
    end

    subgraph Data["Dual-Mode Persistence & Separated Encrypted Object Storage"]
        DB["Production: PostgreSQL 16 + pgvector + SKIP LOCKED<br/>Local Standalone: SQLite + FTS5 + Transactional Queue"]
        Obj["3 Isolated Buckets / Keys:<br/>policy_originals · public_derivatives · citizen_attachments"]
    end

    Client --> Gateway
    Gateway --> Intake
    Gateway --> Casework
    Gateway --> Rules
    Intake -- "Allowlisted Closed-Vocab Codes ONLY<br/>(Zero PII)" --> Urgent
    Intake -- "Allowlisted Closed-Vocab Codes ONLY" --> Fast
    Intake -- "Allowlisted Closed-Vocab Codes ONLY" --> Hybrid
    Hybrid --> ClaimVal
    Casework --> OutboxW
    Casework --> Audit
    Workers --> DB
    Workers --> Obj
    PrivateBoundary --> DB
    PublicBoundary -. "Read-Only Role" .-> DB
```

---

## Technology Stack & Tools Used

| Layer | Technology / Library | Role in CivicOne |
|---|---|---|
| **Web Frontend** | **Next.js 15 (App Router)**, **React 19**, **TypeScript 5.8**, **Turbopack** | Server-side rendering (SSR) for no-JS emergency & search fallback, streaming skeleton states, strict typing, sub-35ms route latency |
| **Icons & Styling** | **Lucide React**, custom CSS Design Tokens (`globals.css`) | Civic iconography, Light/Dark mode palettes (`data-theme`), GIGW font scaling (`data-font-scale`), `prefers-reduced-motion`-safe animations |
| **Backend API** | **Python 3.14**, **FastAPI**, **Uvicorn**, **Pydantic v2 / pydantic-settings** | Modular service-boundary routers, strict schema validation, SSE streaming, CORS & security middleware |
| **Database & Search** | **SQLAlchemy 2.0**, **Alembic**, **PostgreSQL 16 + `pgvector` + `tsvector`** (prod), **SQLite + FTS5** (local) | Relational data across 4 planes (Public, Private, Staff/Ops, Audit), hybrid full-text + vector RRF search, durable `SKIP LOCKED` outbox |
| **Cryptography & Security** | **`cryptography`** (Ed25519, Fernet AES-128-CBC + HMAC-SHA256), `hmac`, `secrets` | Signed release manifests, signed offline emergency bundles, bucket-separated at-rest encryption, webhook HMAC checks, hash-chained audit log |
| **Document Parsing** | **`pypdf`**, **`openpyxl`**, Python `csv`, **`jsonschema`** | Isolated inspection of PDFs/XLSX/CSV/TXT, hidden-sheet/comment/active-content detection, PDF metadata stripping, contract validation |
| **HTTP & AI Adapters** | **`httpx`**, provider-agnostic `GenerationAdapter` | Bounded-timeout external calls for CRM/Appointments/Documents and pluggable LLM (`disabled`, `gemini`, `openai_compatible`, `ollama`) & private Whisper STT |
| **Testing & QA** | **`pytest`**, **`Vitest`**, **React Testing Library**, **Go-Live Eval Harness (`eval/runner.py`)** | Isolated privacy, RBAC, publishing, idempotency, i18n parity, Dark Mode, and Wilson-CI acceptance gate verification |
| **Deployment** | **Docker**, **Docker Compose**, **MinIO (S3)** | Production-parity container stack with isolated `api-public` and `api-gateway` boundaries |

---

## Repository Structure

```text
Citizen Inquiry Project/
├── apps/web/                         # CivicOne Next.js 15 TypeScript web application
│   ├── public/images/                # Bespoke civic photography & illustrations (4 assets)
│   └── src/
│       ├── app/
│       │   ├── [locale]/             # en, hi, ml: Home, Ask (Chat Agent), Schemes, Private Dashboard
│       │   ├── staff/                # Protected 4-role staff workspaces
│       │   └── status/               # Independent public service status page
│       ├── components/               # GovUtilityBar, LanguageDropdown, PortalHeader, CivicEmblem,
│       │                             # ConversationWorkbench, EmergencyBanner, PausableNotices, SiteFooter
│       ├── i18n/dictionaries.ts      # Complete EN / HI / ML dictionaries with unit-tested key parity
│       └── lib/api.ts                # Bounded-timeout serverApiFetch & CSRF-aware client apiFetch
├── services/
│   ├── api/
│   │   ├── app/
│   │   │   ├── main.py               # Gateway middleware (trace ID, size limit, rate limit, CERT-In ICT log)
│   │   │   ├── config.py             # CIA_* environment settings & adapter connection map
│   │   │   ├── db/                   # SQLAlchemy models (4 planes) & PG/SQLite session manager
│   │   │   ├── storage/              # 3 isolated encrypted buckets with distinct keys
│   │   │   ├── security/             # Ed25519/HMAC crypto, session rotation/CSRF, deny-by-default RBAC/ABAC
│   │   │   ├── audit/                # Hash-chained access audit, private case audit, CERT-In 180d ICT logs
│   │   │   ├── intake/               # Closed-vocabulary firewall & multi-turn private intent classifier
│   │   │   ├── public_answer/        # Read-only engine (emergency, cards, hybrid RRF, claim validator)
│   │   │   ├── llm/                  # Provider-agnostic LLM & private-boundary speech adapters
│   │   │   ├── publishing/           # Document inspector/extractor, 2-person approval, signed manifests, withdrawal
│   │   │   ├── rules_engine/         # Deterministic scheme eligibility engine & private ward resolver
│   │   │   ├── casework/             # One-use handoff, drafts, idempotent POST /cases, SLA clocks, webhooks
│   │   │   ├── integrations/         # Contracted CRM, Appointments & Documents adapters (zero mocks)
│   │   │   ├── staff/                # Frontline queue (optimistic locking), 3-panel assist, Manager (k<5 suppression)
│   │   │   └── ops/                  # IT Ops metrics/kill-switches/rollback, deletion jobs & legal holds
│   │   └── cli.py                    # Admin CLI: init-db, generate-keys, register-emergency-bundle,
│   │                                 # verify-audit-chain, replay-deletions
│   └── workers/                      # Isolated background workers (publishing, outbox, attachment, deletion)
├── packages/contracts/               # Strict JSON Schemas (closed vocab, release manifest, adapter contract)
├── eval/runner.py                    # Page 14 Go-Live Quality / Service / Assurance Gate runner
├── infra/                            # Dockerfiles & docker-compose.yml (Postgres+pgvector, MinIO, API, Web)
├── docs/governance/                  # Page 15 Pre-procurement DPDP / CERT-In / GIGW / NIST register
└── tests/                            # Isolated backend invariant suite & evaluation smoke fixtures
```

---

## Key Technical Workflows

### 1. Multi-Turn Public Inquiry & Zero-PII Retrieval Flow
1. Citizen sends a message from `ConversationWorkbench.tsx` to `POST /api/v1/public/inquire` along with `conversation_id`, `prior_turns` (last 10 turns), and `retained_context` (`service_code`, `topic_code`, `jurisdiction_code`, `effective_as_of`, `turn_count`).
2. **Private Intake (`app/intake/firewall.py`)** runs strictly inside the agency boundary:
   - Checks urgent emergency triggers first -> returns Ed25519-verified offline emergency bundle (never implies dispatch).
   - Checks personal casework hints -> recommends authenticated Private Transition.
   - Maps free text against active `TaxonomyCode` entries (supporting multi-intent decomposition). If the message is a contextual follow-up (e.g., *"what about the fees?"*), Private Intake retains the previously confirmed `(service_code, topic_code)` and detects `follow_up_focus` (`fees | deadlines | exceptions | conditions | general`).
3. **Closed-Vocabulary Schema Firewall (`enforce_closed_vocabulary_firewall`)**:
   - Validates the outbound lookup payload strictly against `packages/contracts/closed_vocabulary.schema.json` (`additionalProperties: false`).
   - Scans for accidental email, phone, Aadhaar, or PAN patterns and verifies the codes exist in active agency taxonomy. Raw user text and prior turns **never cross this boundary**.
4. **Read-Only Public Answer Engine (`app/public_answer/engine.py`)**:
   - Checks scoped service kill-switches (`ServiceControl`).
   - **Fast Route**: Exact match on `(service_code, topic_code, jurisdiction_code, language, conditions_key, active_release_version)` against withdrawal-checked `AnswerCard`. Similarity alone never triggers card reuse.
   - **Evidence Route**: Pre-filters `PolicyDocument` & `PolicyPassage` by `classification = PUBLIC`, `status = published`, non-withdrawn, effective date range, jurisdiction, language, and active signed `ReleaseManifest`. Ranks via Reciprocal Rank Fusion (RRF) combining exact term + semantic vector similarity, attaches parent clauses, and checks authority-priority conflicts.
   - **Constrained Generation & Claim Validator (`claim_validator.py`)**: If an LLM provider is configured and `feature:ai_generation` is not suspended, generates structured JSON claims citing `passage_id` + verbatim `quote`. Every amount/unit, date, negation/exception, and official-domain URL (`gov.in`, `nic.in`) is verified deterministically before display; unsupported output is blocked and replaced with `"Staff review needed"`.
   - Logs a non-PII `ServedAnswerRecord` (`answer_id`, `source_document_ids`, `manifest_version`) for exposure-window tracing.

### 2. Verifiable Policy Publishing & Atomic Release Manifests
1. Knowledge Owner submits a source via `POST /api/v1/publishing/documents`.
2. Original bytes are stored immutably in `policy_originals` (encrypted with `policy_storage_key`), SHA-256 hashed, and detached Ed25519 signature verified if supplied.
3. `inspect_and_extract_document` inspects magic bytes and format-specific hazards (hidden Excel sheets, cell comments, PDF `/JavaScript`/`/OpenAction`/`/EmbeddedFiles`, broken fonts, potential unredacted PII). Encrypted or unreadable files are quarantined automatically.
4. Extracted semantic passages retain exact page or sheet/cell coordinates, reuse existing embeddings by `content_hash`, and write sanitized HTML to `public_derivatives`.
5. Independent second Knowledge Owner approves (`authored_by != approved_by` enforced at service layer) -> `publish_signed_manifest` builds candidate FTS/index entries, signs the manifest JSON with Ed25519, and atomically flips `ReleaseManifest.is_active`.
6. **Immediate Withdrawal**: `POST /api/v1/publishing/documents/{id}/withdraw` disables dependent Answer Cards, adds the document to `WithdrawalRecord`, suspends affected services if no valid prior build exists, and returns every exposed `answer_id` and exposure timestamp window.

### 3. Authenticated Casework, Idempotency & Outbox Reconciliation
1. **Private Transition**: `POST /api/v1/private/handoff` creates a 5-minute, one-use `HandoffToken` carrying only allowlisted public context keys. `POST /api/v1/private/handoff/{id}/redeem` consumes the token (`410 Gone` on replay) and rotates both `cia_session` (`HttpOnly`) and `cia_csrf` cookies.
2. **Idempotent `POST /cases`**:
   - Derives resident identity strictly from the authenticated session, verifies `X-CSRF-Token`, checks `Idempotency-Key` uniqueness and canonical `payload_sha256` (`409 Conflict` if mutated payload reuses an existing key).
   - Freezes the approved `CaseDraft` revision and atomically inserts `CaseSubmission` (`202 Accepted`, `official_crm_case_id = None` until CRM acknowledges), `OutboxEvent`, and a routed `WorkQueueItem` with holiday-aware SLA deadline.
3. **Outbox Worker (`services/workers/outbox_worker.py`)**:
   - Uses `FOR UPDATE SKIP LOCKED` on PostgreSQL (transactional fetch on SQLite).
   - After any timeout/unknown outcome, **queries CRM by external tracking reference before retrying**, compares `payload_sha256`, and halts automatic retry into `manual_verification_required` if the CRM cannot reconcile safely.
4. **Webhook Events (`POST /api/v1/webhooks/events`)**: Validates HMAC-SHA256 (`X-Webhook-Signature`), deduplicates `event_id`, rejects stale timestamps, forbids closing cases solely because `"assistant_replied"`, and queues generic portal-pointing notifications respecting IST quiet hours.

### 4. Four-Role RBAC/ABAC, Audit Integrity & Deletion Evidence
- **Deny-by-Default Authorization (`app/security/rbac.py`)**: Staff routes require MFA; privileged roles (`department_manager`, `knowledge_owner`, `it_ops`, `security_lead`) require phishing-resistant auth flags. `verify_case_access` explicitly blocks `IT_OPS` from routine `GET /api/v1/cases/{id}` reads (`403 Forbidden`).
- **Frontline Optimistic Concurrency**: Queue mutations require `expected_version`, returning `409 Conflict` on concurrent edits.
- **Manager Disclosure Suppression**: Counts strictly between `1` and `k-1` (default `k=5`) are masked as `"<5 (suppressed)"`.
- **Tamper-Evident Audit & CERT-In Logs**: `AccessAuditLog` forms a SHA-256 hash chain verifiable via `cli.py verify-audit-chain`. `CertInIctLog` stores 180-day rolling HTTP metadata with hashed client IPs and zero request/chat bodies.
- **Deletion Evidence & Restore Replay (`services/workers/deletion_worker.py`)**: `POST /api/v1/private/deletions` purges eligible saved chats, unsubmitted drafts, and citizen attachments, respects active `LegalHold` records (with review dates), writes `DeletionTombstone` entries, explains retained statutory case records, and supports `cli.py replay-deletions` before reopening restored backups.

---

## Running & Verifying CivicOne

### Local Standalone Mode (SQLite + Encrypted Disk Store)
```powershell
# 1. Start Backend API (port 8000)
services\api\.venv\Scripts\uvicorn.exe app.main:app --app-dir services/api --host 127.0.0.1 --port 8000

# 2. Start Frontend Web Portal (port 3000)
# Option A: Fastest pre-built production SSR (~10-33ms response times)
cd apps\web; npm run build; npm run start

# Option B: Development mode with Turbopack hot reload
cd apps\web; npm run dev
```

### Production Container Mode (PostgreSQL 16 + pgvector + MinIO)
```powershell
docker compose -f infra/docker-compose.yml up --build
```

### Automated Verification Suite
```powershell
# Backend security, zero-PII firewall, multi-turn context, publishing, idempotency & worker tests
services\api\.venv\Scripts\pytest.exe tests/backend -v

# Frontend TypeScript check, i18n parity, Dark Mode & accessibility unit tests, production build
cd apps\web; npm run typecheck; npm run test; npm run build

# Go-Live Quality / Service / Assurance acceptance gate runner
services\api\.venv\Scripts\python.exe eval/runner.py --dataset tests/fixtures/eval_smoke.jsonl

# Audit hash-chain integrity check
services\api\.venv\Scripts\python.exe services/api/cli.py verify-audit-chain
```
