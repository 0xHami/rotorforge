"""Manufacturer 3D models (OUT-016): the files of the asset store, served by name, only when the index lists them with a licence."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from rotorforge_engine.outputs import load_index

from ..util import respond

router = APIRouter(prefix="/api/models", tags=["models"])
MEDIA = {"glb": "model/gltf-binary", "gltf": "model/gltf+json"}


@router.get("")
async def list_models(request: Request) -> JSONResponse:
    s = request.app.state.settings
    index = load_index(s.path(s.models_dir))
    return respond({"models": [a.__dict__ for a in index.values()], "dir": str(s.path(s.models_dir))})


@router.get("/{file}")
async def get_model(file: str, request: Request) -> FileResponse:
    s = request.app.state.settings
    d = s.path(s.models_dir)
    index = load_index(d)
    asset = next((a for a in index.values() if a.file == file), None)
    if asset is None:
        raise HTTPException(404, f"no model file {file!r} in the asset store index")
    return FileResponse(d / asset.file, media_type=MEDIA.get(asset.format, "application/octet-stream"), headers={"X-Model-Licence": asset.licence})
