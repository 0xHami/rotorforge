"""Server-rendered pages (Jinja2) with Vue islands (docs/08). Templates live in rotorforge_web/templates; when they are not built yet a plain
placeholder page is served so the API and its tests never depend on the front end."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from .health import health_payload

router = APIRouter(tags=["pages"])

PAGES = {
    "/": "home.html", "/build": "build/index.html", "/catalogue": "catalogue/index.html", "/admin/policy": "admin/policy.html",
    "/admin/ingest": "admin/ingest.html", "/workshop": "workshop.html", "/designs": "designs.html",
}


def _templates(request: Request):
    st = request.app.state
    tpl = getattr(st, "templates", None)
    if tpl is None:
        tdir = st.settings.path(st.settings.web_dir) / "templates"
        if tdir.exists():
            from fastapi.templating import Jinja2Templates

            tpl = Jinja2Templates(directory=str(tdir))
            tpl.env.globals["vite"] = vite_tags(st.settings)
        else:
            tpl = False
        st.templates = tpl
    return tpl or None


def vite_tags(settings):
    """Asset tags for an island entry: from the Vite manifest when built, from the dev server while developing, else a comment."""
    dist = settings.path(settings.web_dir) / "static" / "dist"
    manifest_path = dist / ".vite" / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}

    def tags(entry: str) -> str:
        if settings.vite_dev_url:
            return f'<script type="module" src="{settings.vite_dev_url}/@vite/client"></script><script type="module" src="{settings.vite_dev_url}/{entry}"></script>'
        m = manifest.get(entry)
        if not m:
            return f"<!-- vite: no built asset for {entry}; run npm run build in rotorforge_web -->"
        out = "".join(f'<link rel="stylesheet" href="/static/{c}">' for c in m.get("css", []))
        return out + f'<script type="module" src="/static/{m["file"]}"></script>'

    return tags


NEEDED_FOR_A_BUILD = {"motor": "motors", "propeller": "propellers", "esc": "ESCs", "battery": "packs", "frame": "frames"}


def banner(request: Request) -> dict:
    """WEB-019: every page says which catalogue it shows. The service only ever loads the sourced directory; the fixture text
    appears solely when a test injects the synthetic catalogue."""
    h = health_payload(request)
    if h["catalogue_kind"] == "synthetic_fixture":
        text = "SYNTHETIC FIXTURE: not real parts"
    else:
        f = h["listing_freshness"]
        text = f"catalogue {h['catalogue_hash']}: {h['sourced_components']} sourced parts"
        text += f", prices {f['oldest']} to {f['newest']}" if f["oldest"] else ", no listings yet"
        present = {getattr(c.category, "value", c.category) for c in request.app.state.cat.components.values()}
        missing = [label for cat, label in NEEDED_FOR_A_BUILD.items() if cat not in present]
        if missing:
            text += f"; no {', '.join(missing)} yet, so every build refuses until the acquisition runs fill the catalogue"
    return {"kind": h["catalogue_kind"], "text": text, "health": h}


def _placeholder(request: Request, path: str) -> HTMLResponse:
    b = banner(request)
    return HTMLResponse(f"<!doctype html><html><head><meta charset='utf-8'><title>Rotorforge</title></head><body>"
                        f"<p data-testid='catalogue-banner'>{b['text']}</p><h1>Rotorforge</h1><p>Front end not built yet for {path}. "
                        f"The API is live: <a href='/docs'>/docs</a>, <a href='/health'>/health</a>.</p></body></html>")


def _render(request: Request, template: str, **ctx):
    tpl = _templates(request)
    if tpl is None or not (Path(tpl.env.loader.searchpath[0]) / template).exists():  # type: ignore[union-attr]
        return _placeholder(request, request.url.path)
    return tpl.TemplateResponse(request, template, {"banner": banner(request), "settings": request.app.state.settings, **ctx})


@router.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return _render(request, "home.html")


@router.get("/build", response_class=HTMLResponse)
async def build_page(request: Request, mode: str = "profiles", profile: str | None = None):
    return _render(request, "build/index.html", mode=mode, profile=profile)


@router.get("/build/{run_id}", response_class=HTMLResponse)
async def result_page(request: Request, run_id: str):
    return _render(request, "build/result.html", run_id=run_id)


@router.get("/catalogue", response_class=HTMLResponse)
async def catalogue_page(request: Request):
    return _render(request, "catalogue/index.html")


@router.get("/catalogue/{component_id}", response_class=HTMLResponse)
async def component_page(request: Request, component_id: str):
    return _render(request, "catalogue/component.html", component_id=component_id)


@router.get("/admin/policy", response_class=HTMLResponse)
async def admin_policy(request: Request):
    return _render(request, "admin/policy.html")


@router.get("/admin/ingest", response_class=HTMLResponse)
async def admin_ingest(request: Request):
    return _render(request, "admin/ingest.html")


@router.get("/workshop", response_class=HTMLResponse)
async def workshop(request: Request):
    return _render(request, "workshop.html")


@router.get("/designs", response_class=HTMLResponse)
async def designs(request: Request):
    return _render(request, "designs.html")


