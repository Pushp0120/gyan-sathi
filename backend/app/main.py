"""Gyan Sathi — FastAPI application entry point."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.database import Base, engine

settings = get_settings()
logging.basicConfig(level=getattr(logging, settings.log_level, "INFO"),
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("gyansathi")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Ensure every model is registered, then create tables table-by-table so a
    # single unsupported type (e.g. pgvector on SQLite dev) doesn't block the rest.
    import app.models  # noqa: F401

    try:
        from sqlalchemy import text

        if settings.database_url.startswith("postgresql"):
            with engine.begin() as conn:
                conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        Base.metadata.create_all(bind=engine)
        # Lightweight migrations for columns added after first release.
        # Run on every dialect (SQLite dev DBs included); each statement gets
        # its own transaction so one failure never blocks the rest.
        for stmt in (
            "ALTER TABLE knowledge_documents ADD COLUMN IF NOT EXISTS raw_text TEXT",
            "ALTER TABLE knowledge_documents ADD COLUMN IF NOT EXISTS doc_type VARCHAR(20) DEFAULT 'notes'",
            "ALTER TABLE knowledge_chunks ADD COLUMN IF NOT EXISTS doc_type VARCHAR(20) DEFAULT 'notes'",
        ):
            try:
                with engine.begin() as conn:
                    conn.execute(text(stmt))
            except Exception:
                # SQLite lacks IF NOT EXISTS and raises on duplicate columns.
                pass
        logger.info("Database ready (all tables ensured)")
    except Exception:
        created = 0
        for table in Base.metadata.sorted_tables:
            try:
                table.create(bind=engine, checkfirst=True)
                created += 1
            except Exception:
                pass
        logger.warning("Partial table creation: %d/%d tables", created,
                       len(Base.metadata.sorted_tables))
    yield


app = FastAPI(
    title="Gyan Sathi API",
    description="ગુજરાતી વિદ્યાર્થીઓનો AI અભ્યાસ સાથી — Gujarat Board Std 9–10 AI tutor",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(GZipMiddleware, minimum_size=1024)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "microphone=(self), camera=()"
    return response


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": "કંઈક સમસ્યા આવી છે. કૃપા કરીને થોડીવાર પછી ફરી પ્રયાસ કરો."},
    )


# ---- Routers
from app.api import admin, auth, chat, progress, quizzes, subjects, subscriptions, uploads  # noqa: E402

app.include_router(auth.router)
app.include_router(chat.router)
app.include_router(subjects.router)
app.include_router(uploads.router)
app.include_router(quizzes.router)
app.include_router(progress.router)
app.include_router(subscriptions.router)
app.include_router(admin.router)


@app.get("/api/health")
def health(ai_probe: int = 0):
    """Liveness plus AI wiring. ``?ai_probe=1`` also runs one tiny live call.

    Without this the only evidence of a provider failure was a Gujarati bubble
    in the app; the probe reports the machine-readable code and the upstream
    body that produced it.
    """
    import os
    import time

    from app.core.config import get_settings
    from app.services.ai_service import AIServiceError, choose_model, get_ai_provider

    s = get_settings()
    payload = {
        "status": "ok",
        "app": "Gyan Sathi",
        "tagline": "તમારો અભ્યાસ, અમારો સાથી",
        "commit": (os.environ.get("VERCEL_GIT_COMMIT_SHA") or "")[:12],
        "ai": {
            "provider": s.ai_provider,
            "key_set": bool(s.nvidia_api_key or s.groq_api_key),
            "base_url": s.nvidia_base_url if s.ai_provider != "groq" else s.groq_base_url,
            "model": s.ai_model,
            "model_advanced": s.ai_model_advanced,
            "fallbacks": s.ai_model_fallback_list,
        },
    }
    if not ai_probe:
        return payload

    started = time.time()
    probe: dict = {}
    try:
        provider = get_ai_provider()
        probe["provider"] = provider.name
        base_url = getattr(provider, "base_url", "")
        if base_url:
            # /models names the ids this key can actually call, which is how a
            # retired model id gets identified instead of guessed at.
            try:
                import requests as _requests

                listing = _requests.get(f"{base_url.rstrip('/')}/models",
                                        headers=provider._headers(), timeout=20)
                if listing.ok:
                    probe["served_models"] = [
                        m.get("id") for m in (listing.json().get("data") or []) if m.get("id")
                    ][:80]
            except Exception:  # noqa: BLE001 — diagnostics only
                pass
        out = provider.chat([{"role": "user", "content": "Hi"}],
                            model=choose_model("ask"), temperature=0.0,
                            max_tokens=16, stream=False)
        probe.update(ok=True, answer=(out.get("content") or "")[:160])
        # The chat UI uses the streaming path; probe it exactly the same way.
        try:
            stream = provider.chat([{"role": "user", "content": "Hi"}],
                                   model=choose_model("ask"), temperature=0.0,
                                   max_tokens=32, stream=True)
            got: list[str] = []
            for piece in stream:
                got.append(piece)
                if len(got) >= 5:
                    break
            probe["stream"] = {"ok": bool(got), "pieces": len(got),
                               "sample": "".join(got)[:160]}
        except AIServiceError as exc:
            probe["stream"] = {"ok": False, "code": exc.code,
                               "detail": (exc.detail or exc.message)[:800]}
        except Exception as exc:  # noqa: BLE001
            probe["stream"] = {"ok": False, "code": "exception",
                               "detail": f"{type(exc).__name__}: {exc}"[:800]}
        # RAG retrieval embeds the question before any chat call.
        try:
            vec = provider.embed(["hi"])
            probe["embed_ok"] = len(vec[0]) if vec else 0
        except Exception as exc:  # noqa: BLE001
            probe["embed_ok"] = f"{type(exc).__name__}: {exc}"[:300]
        # Which embedding ids still answer, and at what dimension (the stored
        # vectors are 2048-dim, so a replacement must match).
        import requests as _rq

        probe["embed_try"] = []
        for candidate in (s.ai_embedding_model, "nvidia/nemotron-3.5-embed-1b",
                          "nvidia/nemotron-3.5-embed-8b", "nvidia/embed-qa-4",
                          "nvidia/nv-embedqa-mistral-7b-v2"):
            entry: dict = {"model": candidate}
            try:
                r = _rq.post(f"{s.nvidia_base_url.rstrip('/')}/embeddings",
                             headers=provider._headers(), timeout=25,
                             json={"input": ["hi"], "model": candidate,
                                   "input_type": "query", "encoding_format": "float"})
                entry["status"] = r.status_code
                if r.ok:
                    entry["dim"] = len(r.json()["data"][0]["embedding"])
                else:
                    entry["body"] = r.text[:120]
            except Exception as exc:  # noqa: BLE001
                entry["status"] = f"{type(exc).__name__}: {exc}"[:120]
            probe["embed_try"].append(entry)
        # Full-fidelity tutor call: the same system prompts the app sends.
        try:
            from app.prompts.gujarati_tutor import build_system_prompt, build_user_context

            tutor_msgs = [
                {"role": "system", "content": build_system_prompt("ask")},
                {"role": "system", "content": build_user_context(10, None, None, "gu")},
                {"role": "user", "content": "પ્રકાશસંશ્લેષણ એટલે શું? ટૂંકમાં સમજાવો."},
            ]
            stream = provider.chat(tutor_msgs, model=choose_model("ask"),
                                   temperature=0.2, max_tokens=64, stream=True)
            got2: list[str] = []
            for piece in stream:
                got2.append(piece)
                if len(got2) >= 12:
                    break
            probe["tutor"] = {"ok": bool(got2), "pieces": len(got2),
                             "sample": "".join(got2)[:160]}
        except AIServiceError as exc:
            probe["tutor"] = {"ok": False, "code": exc.code,
                              "detail": (exc.detail or exc.message)[:800]}
        except Exception as exc:  # noqa: BLE001
            probe["tutor"] = {"ok": False, "code": "exception",
                              "detail": f"{type(exc).__name__}: {exc}"[:800]}
    except AIServiceError as exc:
        probe.update(ok=False, code=exc.code, detail=(exc.detail or exc.message)[:800])
    except Exception as exc:  # noqa: BLE001 — diagnostics must never 500
        probe.update(ok=False, code="exception",
                     detail=f"{type(exc).__name__}: {exc}"[:800])
    probe["ms"] = int((time.time() - started) * 1000)
    payload["ai_probe"] = probe
    return payload
