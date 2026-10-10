"""SYNTHETIC large catalogue for performance tests (TST-003 / ENG-103). Not real parts.

Clones the synthetic fixture's components with small numeric perturbations and new ids until the
catalogue holds the requested number of components. Thrust tables are copied unchanged, so the
physics stays self-consistent per clone family; the point is search volume, not realism. Never
copy anything from here into catalog_data/.
"""
from __future__ import annotations

from rotorforge_engine.catalog.store import Catalogue
from rotorforge_engine.schema import Battery, Category, Frame, Listing, Motor, Powertrain, Propeller

from synthetic_catalogue import synthetic_catalogue

_SKIP = {Category.POWERTRAIN, Category.STACK}


def _clone(c, j: int):
    f = 1.0 + 0.012 * j
    upd: dict = {"id": f"{c.id}-V{j}", "mpn": f"{c.mpn}-V{j}", "name": f"{c.name} variant {j}"}
    if c.mass_g is not None:
        upd["mass_g"] = round(c.mass_g * (1.0 + 0.005 * j), 3)
    if isinstance(c, Motor):
        upd["kv"] = round(c.kv * (1.0 + 0.004 * j), 1)
    elif isinstance(c, Propeller):
        upd["pitch_in"] = round(c.pitch_in * (1.0 + 0.01 * j), 2)
        if c.mass_g_each is not None:
            upd["mass_g_each"] = round(c.mass_g_each * (1.0 + 0.005 * j), 3)
    elif isinstance(c, Battery):
        upd["capacity_mah"] = round(c.capacity_mah * f)
        upd["mass_g"] = round((c.mass_g or 0.0) * f, 1)
    elif isinstance(c, Frame):
        upd["wheelbase_mm"] = round(c.wheelbase_mm * (1.0 + 0.003 * j), 1)
    return c.model_copy(update=upd)


def large_catalogue(n_components: int = 2000) -> Catalogue:
    base = synthetic_catalogue()
    cat = Catalogue()
    cat.kind = "synthetic_fixture"
    for s in base.sources.values():
        cat.add_source(s)
    originals = list(base.components.values())
    for c in originals:
        cat.add_component(c)
        for l in base.listings.get(c.id, []):
            cat.add_listing(l)
    j = 1
    while len(cat.components) < n_components:
        for c in originals:
            if len(cat.components) >= n_components:
                break
            if c.category in _SKIP or isinstance(c, Powertrain):
                continue
            cl = _clone(c, j)
            cat.add_component(cl)
            for l in base.listings.get(c.id, []):
                cat.add_listing(Listing(**{**l.model_dump(), "component_id": cl.id, "url": f"{l.url}-v{j}", "price_usd": round(l.price_usd * (1.0 + 0.02 * j), 2)}))
        j += 1
    cat.rebuild_summaries()
    return cat


if __name__ == "__main__":
    import json

    c = large_catalogue()
    print(json.dumps(c.stats(), indent=1))
