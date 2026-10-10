"""Manufacturer 3D models by component id (OUT-016): an asset store the scene points at when a model exists.

`catalog_data/models/index.json` lists `{component_id, file, format, licence, source_url, retrieved_at, note}`; the
files sit next to it. Nothing here parses geometry: the scene gets a `model` reference (URL, licence, source) for
objects whose component has a model, and the web viewer replaces the primitive with the loaded glTF. A model enters
the store only with its licence recorded (manufacturers publish STEP or GLB under their own terms), like any source.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

DEFAULT_MODELS_DIR = Path(__file__).resolve().parents[2] / "catalog_data" / "models"
SAFE_FORMATS = ("glb", "gltf")


@dataclass
class ModelAsset:
    component_id: str
    file: str
    format: str
    licence: str
    source_url: str | None = None
    retrieved_at: str | None = None
    note: str | None = None

    def ref(self, url_prefix: str = "/api/models/") -> dict:
        return {"url": f"{url_prefix}{self.file}", "format": self.format, "licence": self.licence, "source_url": self.source_url, "retrieved_at": self.retrieved_at}


def load_index(models_dir: str | Path | None = None) -> dict[str, ModelAsset]:
    """component_id -> asset, for the entries whose file exists. A missing index is an empty store."""
    d = Path(models_dir) if models_dir else DEFAULT_MODELS_DIR
    idx = d / "index.json"
    if not idx.exists():
        return {}
    out: dict[str, ModelAsset] = {}
    data = json.loads(idx.read_text())
    for row in data.get("models", data if isinstance(data, list) else []):
        fmt = str(row.get("format", Path(row.get("file", "")).suffix.lstrip(".") or "glb")).lower()
        if fmt not in SAFE_FORMATS or not row.get("file") or not (d / row["file"]).exists() or "/" in row["file"] or row["file"].startswith("."):
            continue
        out[row["component_id"]] = ModelAsset(row["component_id"], row["file"], fmt, str(row.get("licence", "unknown")), row.get("source_url"), row.get("retrieved_at"), row.get("note"))
    return out


def write_index(models_dir: str | Path, assets: list[ModelAsset]) -> None:
    d = Path(models_dir)
    d.mkdir(parents=True, exist_ok=True)
    (d / "index.json").write_text(json.dumps({"models": [a.__dict__ for a in assets]}, indent=1))


def attach_models(scene: dict, models_dir: str | Path | None = None, url_prefix: str = "/api/models/") -> dict:
    """Add a `model` reference to every scene object whose component_id has an asset; returns the scene."""
    index = load_index(models_dir)
    if not index:
        return scene
    for o in scene.get("objects", []):
        cid = o.get("component_id")
        if cid and cid in index:
            o["model"] = index[cid].ref(url_prefix)
    scene["models_available"] = sorted({o["component_id"] for o in scene.get("objects", []) if o.get("model")})
    return scene
