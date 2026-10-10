"""GLB export of the scene (OUT-017) through trimesh: the same boxes, cylinders and discs the viewer draws, in mm.

Assumes `trimesh` is installed (the `cad` extra); the import is lazy so the engine imports without it. Every object
becomes one mesh named by its scene id, with its colour as face colours, rotated about z and translated to its
position; the viewer's z-up convention is kept, so a GLB opened elsewhere needs a z-up setting (GLTF viewers
usually assume y-up; the export notes say so).
"""
from __future__ import annotations

from typing import Any


def _hex_to_rgba(color: str, opacity: float | None) -> list[int]:
    c = color.lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    return [r, g, b, int(255 * (opacity if opacity is not None else 1.0))]


def scene_to_glb(scene: dict[str, Any]) -> bytes:
    """Binary glTF of the scene JSON (`scene_from_build`). Raises RuntimeError with the install hint when trimesh is missing."""
    try:
        import trimesh
        from trimesh.transformations import rotation_matrix, translation_matrix
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("pip install trimesh (the 'cad' extra) for GLB export") from e
    out = trimesh.Scene()
    for o in scene.get("objects", []):
        a, b, c = o["size"]
        if o["shape"] == "box":
            mesh = trimesh.creation.box(extents=[a, b, c])
        elif o["shape"] == "cylinder":
            mesh = trimesh.creation.cylinder(radius=a / 2.0, height=c, sections=32)
        else:  # disc
            mesh = trimesh.creation.cylinder(radius=a / 2.0, height=max(c, 0.5), sections=48)
        mesh.visual.face_colors = _hex_to_rgba(o.get("color", "#888888"), o.get("opacity"))
        t = translation_matrix(o["pos"])
        if o.get("rot_z"):
            t = t @ rotation_matrix(float(o["rot_z"]), [0, 0, 1])
        mesh.apply_transform(t)
        out.add_geometry(mesh, node_name=o["id"], geom_name=o["id"])
    out.metadata["units"] = scene.get("units", "mm")
    out.metadata["up_axis"] = "z"
    out.metadata["title"] = scene.get("title", "")
    data = out.export(file_type="glb")
    return bytes(data) if not isinstance(data, bytes) else data


def glb_object_names(data: bytes) -> list[str]:
    """The geometry names inside a GLB (for tests and the asset store check)."""
    import io

    import trimesh

    loaded = trimesh.load(io.BytesIO(data), file_type="glb")
    if isinstance(loaded, trimesh.Scene):
        return sorted(loaded.geometry.keys())
    return ["mesh"]
