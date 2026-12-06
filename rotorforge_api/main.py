"""create_app(): the FastAPI service (docs/SERVICE.md).

The app owns one Catalogue, one Policy and one Engine in memory plus the database engine.
`startup()` is async and separate from the lifespan so tests can call it explicitly; in
production the lifespan calls it. The catalogue is the sourced directory and nothing else
(API-017 / WEB-019): when it holds no parts the service runs on an empty catalogue, every page
says so, and every build refuses. The synthetic fixture lives in tests/ and reaches the service
only when a test injects it through `create_app(catalogue=...)` (owner's instruction, 2026-10-10:
the catalogue is either true or absent).
"""
from __future__ import annotations

from collections.abc import Mapping
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from rotorforge_db import from_db, make_engine, session_factory
from rotorforge_db.migrate import upgrade
from rotorforge_db.repo import (
    DEFAULT_POLICY_NAME,
    PolicyRepo,
    ProfileRepo,
)
from rotorforge_engine import Catalogue, Engine, Policy, __version__
from rotorforge_engine.catalog.access import load_register, with_register_licence
from rotorforge_engine.schema import ComponentBase, Source
from rotorforge_engine.schema.provenance import synthetic_citations
from rotorforge_llm import make_client

from .routes import build as build_routes
from .routes import catalogue as catalogue_routes
from .routes import chat as chat_routes
from .routes import designs as designs_routes
from .routes import health as health_routes
from .routes import ingest as ingest_routes
from .routes import models as models_routes
from .routes import outputs as outputs_routes
from .routes import pages as pages_routes
from .routes import policy as policy_routes
from .routes import profiles as profiles_routes
from .routes import tools as tools_routes
from .routes import workshop as workshop_routes
from .settings import Settings
from .ws import live as live_ws


def served(component: ComponentBase, sources: Mapping[str, Source]) -> bool:
    """Whether the service may serve a component: never one that cites the synthetic test fixture's source (`synthetic_citations`,
    with `sources` the register it is read against). The fixture is classed manufacturer so the engine's tests build on it (CAT-052)."""
    return not synthetic_citations(component.model_dump(mode="json"), sources)


def drop_synthetic(cat: Catalogue) -> int:
    """Take every component citing the synthetic test fixture out of a catalogue the service serves, and the fixture's sources with
    them (CAT-052); returns how many components left."""
    gone = [cid for cid, c in cat.components.items() if not served(c, cat.sources)]
    for cid in gone:
        cat.remove_component(cid)
    for sid in [sid for sid, s in cat.sources.items() if s.is_synthetic]:
        del cat.sources[sid]
    cat.rebuild_summaries()
    return len(gone)


def load_catalogue(settings: Settings) -> tuple[Catalogue, list[str]]:
    """The sourced catalogue directory, or an empty catalogue when it holds no parts yet; notes for /health say which. A component
    citing the synthetic test fixture's source is never served (`drop_synthetic`)."""
    notes: list[str] = []
    cat_dir = settings.path(settings.catalog_dir)
    has_parts = (cat_dir / "components.json").exists() or (cat_dir / "components").exists()
    cat = Catalogue.load_dir(cat_dir) if has_parts else Catalogue()
    cat.kind = "sourced"
    dropped = drop_synthetic(cat)
    if dropped:
        notes.append(f"catalogue: {dropped} components citing the synthetic test fixture left out (test data is never served)")
    if cat.components:
        notes.append(f"catalogue: {cat_dir} ({len(cat.components)} components)")
    else:
        notes.append(f"catalogue: {cat_dir} holds no parts yet; every build refuses until the acquisition runs fill it (docs/ACQUISITION.md)")
    return cat, notes


async def startup(app: FastAPI) -> None:
    s: Settings = app.state.settings
    cat, notes = (app.state.cat_override, ["catalogue: injected"]) if app.state.cat_override is not None else load_catalogue(s)
    policy = app.state.policy_override
    if policy is None:
        pp = s.path(s.policy_path)
        policy = Policy.load(pp) if pp.exists() else Policy()
    db = make_engine(s.database_url)
    if s.migrate_on_start:
        await upgrade(db, "head")
    sessions = session_factory(db)
    policy_row_id = None
    async with sessions() as session:
        repo = PolicyRepo(session)
        latest = await repo.latest(DEFAULT_POLICY_NAME)
        if latest is not None and app.state.policy_override is None:
            stored = PolicyRepo.load(latest)
            if stored.version >= policy.version:
                policy = stored  # admin edits made through the API outlive a restart
                notes.append(f"policy: database version {stored.version}")
            policy_row_id = latest.id
        if latest is None or PolicyRepo.load(latest).hash() != policy.hash() or latest.version != policy.version:
            row = await repo.save(policy, created_by="startup")
            policy_row_id = row.id
        if s.seed_on_start:
            pdir = s.path(s.profiles_dir)
            if pdir.exists():
                await ProfileRepo(session).seed_from_dir(pdir)
        # components promoted through the API live in the database; merge them into the in-memory catalogue, never one citing the
        # synthetic test fixture, nor the fixture's source (CAT-052)
        db_cat = await from_db(session)
        added = 0
        for c in db_cat.components.values():
            if c.id not in cat.components and db_cat.is_sourced(c) and served(c, db_cat.sources):
                cat.add_component(c)
                for l in db_cat.listings.get(c.id, []):
                    cat.add_listing(l)
                added += 1
        register = load_register()  # a source from the database takes its row's licence, as at its upload (SCR-048)
        for src in db_cat.sources.values():
            if src.id not in cat.sources and not src.is_synthetic:
                cat.add_source(with_register_licence(src, register))
        if added:
            cat.rebuild_summaries()
            notes.append(f"catalogue: {added} components merged from the database")
        await session.commit()
    app.state.cat = cat
    app.state.policy = policy
    app.state.policy_row_id = policy_row_id
    app.state.engine = Engine(cat, policy)
    app.state.db = db
    app.state.sessions = sessions
    app.state.notes = notes


async def shutdown(app: FastAPI) -> None:
    db = getattr(app.state, "db", None)
    if db is not None:
        await db.dispose()


def create_app(settings: Settings | None = None, catalogue: Catalogue | None = None, policy: Policy | None = None) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await startup(app)
        try:
            yield
        finally:
            await shutdown(app)

    app = FastAPI(title="Rotorforge", version=__version__, lifespan=lifespan, docs_url=None, openapi_url="/openapi.json")

    @app.get("/docs", include_in_schema=False)
    async def api_docs():  # the interactive documentation, with the Rotorforge mark in its tab instead of the framework's
        return get_swagger_ui_html(openapi_url=app.openapi_url or "/openapi.json", title="Rotorforge API", swagger_favicon_url="/favicon.svg")

    app.state.settings = settings
    app.state.cat_override = catalogue
    app.state.policy_override = policy
    app.state.llm_settings = settings.llm_settings()
    app.state.llm_client = make_client(app.state.llm_settings)  # None when Mode 3 is off (docs/SERVICE.md)
    app.state.chat_sessions = {}
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"])

    @app.middleware("http")
    async def api_key_gate(request: Request, call_next):  # API-014
        key = request.app.state.settings.api_key
        if key and request.url.path.startswith("/api") and request.headers.get("X-API-Key") != key:
            return JSONResponse({"detail": "missing or wrong X-API-Key"}, status_code=401)
        return await call_next(request)

    for r in (health_routes.router, build_routes.router, catalogue_routes.router, policy_routes.router, profiles_routes.router, designs_routes.router,
              outputs_routes.router, ingest_routes.router, tools_routes.router, chat_routes.router, models_routes.router, workshop_routes.router, live_ws.router):
        app.include_router(r)
    dist = settings.path(settings.web_dir) / "static" / "dist"
    if dist.exists():
        app.mount("/static", StaticFiles(directory=str(dist)), name="static")
    app.include_router(pages_routes.router)
    return app


def default_app() -> FastAPI:
    """`uvicorn rotorforge_api.main:app`."""
    return create_app()


app = default_app()
