"""Main FastAPI entry layer enforcing trace IDs, payload limits, rate controls, and CERT-In ICT logs (Page 5, 11, 15)."""

from __future__ import annotations

import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.audit.logger import record_cert_in_ict_log
from app.casework.router import router as casework_router
from app.config import Settings, get_settings
from app.db.session import get_db, init_db
from app.ops.router import router as ops_router
from app.public_answer.router import router as public_router
from app.publishing.router import router as publishing_router
from app.staff.router import router as staff_router


class AdaptiveRateLimiter:
    """In-memory sliding window rate limiter (replaced by Redis/gateway in multi-replica deployments)."""

    def __init__(self, max_requests_per_minute: int = 180) -> None:
        self.max_rpm = max_requests_per_minute
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, client_key: str) -> bool:
        now = time.monotonic()
        bucket = self._hits[client_key]
        while bucket and now - bucket[0] > 60.0:
            bucket.popleft()
        if len(bucket) >= self.max_rpm:
            return False
        bucket.append(now)
        return True


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    rate_limiter = AdaptiveRateLimiter(max_requests_per_minute=240)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        init_db(cfg)
        yield

    app = FastAPI(
        title="CivicOne API",
        version="1.0.0",
        description=(
            "CivicOne — Modular municipal inquiry platform enforcing zero-PII public retrieval, "
            "signed policy manifests, authoritative casework boundaries, and 4-role staff separation."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_allowed_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token", "Idempotency-Key", "X-Webhook-Signature"],
    )

    @app.middleware("http")
    async def entry_gateway_middleware(request: Request, call_next) -> Response:
        # 1. Assign random trace ID (Page 5)
        trace_id = uuid.uuid4().hex
        request.state.trace_id = trace_id

        # 2. Enforce request size limit (Page 5)
        content_length = request.headers.get("content-length")
        max_allowed = (
            cfg.max_attachment_bytes
            if request.url.path.endswith("/attachments") or request.url.path.endswith("/transcribe")
            else cfg.max_request_body_bytes
        )
        if content_length and content_length.isdigit() and int(content_length) > max_allowed:
            return JSONResponse(
                status_code=413,
                content={"detail": "Request payload exceeds maximum permitted size."},
                headers={"X-Trace-Id": trace_id},
            )

        # 3. Adaptive traffic control (skipped in unit tests to prevent flaky bursts)
        client_ip = request.client.host if request.client else "unknown"
        if cfg.environment != "test" and not rate_limiter.allow(client_ip):
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many requests. Please wait a moment before retrying."},
                headers={"X-Trace-Id": trace_id, "Retry-After": "15"},
            )

        response: Response = await call_next(request)
        response.headers["X-Trace-Id"] = trace_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

        # 4. Suppress caching on all private & staff routes (Page 3, 6)
        if request.url.path.startswith(("/api/v1/private", "/api/v1/cases", "/api/v1/staff", "/api/v1/ops")):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"

        # 5. Record CERT-In 180-day rolling ICT log WITHOUT request/chat bodies (Page 6, 15)
        try:
            gen = get_db()
            db = next(gen)
            try:
                record_cert_in_ict_log(
                    db,
                    trace_id=trace_id,
                    http_method=request.method,
                    route_template=request.url.path,
                    status_code=response.status_code,
                    client_ip=client_ip,
                )
                db.commit()
            finally:
                try:
                    next(gen)
                except StopIteration:
                    pass
        except Exception:
            pass  # Never block citizen emergency access if ICT log write transiently fails

        return response

    # Mount routers respecting isolated service_boundary deployments (Page 5)
    boundary = cfg.service_boundary
    if boundary in ("all", "public_answer", "private_intake"):
        app.include_router(public_router)
    if boundary in ("all", "casework"):
        app.include_router(casework_router)
    if boundary in ("all", "publishing"):
        app.include_router(publishing_router)
    if boundary in ("all", "staff_ops"):
        app.include_router(staff_router)
        app.include_router(ops_router)

    @app.get("/healthz")
    def healthz():
        return {"ok": True, "boundary": boundary}

    return app


app = create_app()
