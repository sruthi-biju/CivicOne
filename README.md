# CivicOne

Production-aligned modular municipal platform for **housing, permits, and social services** across **English (`en`)**, **Hindi (`hi`)**, and **Malayalam (`ml`)**.

> For a complete plain-English and deep technical breakdown of architecture, tools, and workflows, see [project.md](project.md).

## Core Architectural Guarantees
- **Zero-PII Public Retrieval Boundary**: Raw resident text, identifiers, and addresses stay inside Private Intake. Only schema-validated closed-vocabulary codes (`packages/contracts/closed_vocabulary.schema.json`) cross into the read-only Public Answer Service.
- **Verifiable Policy Publishing**: Immutable signed originals, hidden-sheet/active-content inspection, meaning-preserving extraction with page/cell coordinates, two-person independent approval (`author != approver`), Ed25519 signed release manifests, atomic index switch, immediate withdrawal blocking, and exposure-window tracing by `answer_id`.
- **Order of Decisions & Claim Validation**: Urgent signed offline emergency fallback -> Reviewed Answer Cards -> Hybrid FTS + Vector RRF Evidence Retrieval -> Optional provider-agnostic constrained generation (`disabled`, `gemini`, `openai_compatible`, `ollama`) gated by deterministic claim & official-domain link validation.
- **Strict No-Mock / No-Seed Runtime**: Zero synthetic inquiries, fake policies, sample accounts, or mock connectors exist in runtime code. Unconnected authoritative integrations remain safely disabled and surface official alternatives.
- **4-Role Staff Separation**: Frontline Queue (optimistic concurrency lock + 3-panel Agent Assist), Department Manager (small-group disclosure suppression), Knowledge Owner (review inbox, version diff, 2-person approval), and IT Operations (latency/cost/kill-switches/rollback with **zero routine case-reading permission**).

## Quick Local Run (Standalone SQLite + Next.js)

### 1. Backend API (Python 3.11+)
```powershell
services\api\.venv\Scripts\uvicorn.exe app.main:app --app-dir services/api --host 127.0.0.1 --port 8000
```

### 2. Web Portal (Node 22+)
```powershell
cd apps\web
npm run dev
```
Open `http://localhost:3000/en`, `/hi`, `/ml`, `/status`, or `/staff`.

### 3. Production Deployment (PostgreSQL + pgvector + MinIO)
```powershell
docker compose -f infra/docker-compose.yml up --build
```

## Verification Commands
```powershell
# Backend unit, integration, privacy-firewall, RBAC, and worker tests
services\api\.venv\Scripts\pytest.exe tests/backend -v

# Frontend typecheck, i18n/a11y unit tests, and production SSR build
cd apps\web; npm run typecheck; npm run test; npm run build

# Go-live acceptance gate runner
services\api\.venv\Scripts\python.exe eval/runner.py --dataset tests/fixtures/eval_smoke.jsonl
```
