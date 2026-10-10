"""Bring the contractor's v9 JSON exports in as UNSOURCED candidates (DECISIONS.md §5).

Every field is tagged MIGRATED_UNSOURCED from a source of class UNSOURCED, so nothing
here can enter a build until it has been re-sourced from the manufacturer or a
professional database. His seller URLs are kept as seeds for the listing scraper;
their prices and stock are from September 2026 and are not loaded as listings.

    python -m rotorforge_engine.catalog.ingest.migrate_contractor --src <dir with *.json> --out catalog_data/candidates
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import date
from pathlib import Path

from ...schema.provenance import Derivation, Licence, PublisherClass, Source

SRC = Source(id="src-contractor-files-v9", url="file://contractor/Hamed_Kohi_Package_v9", publisher="contractor files (unsourced)",
             publisher_class=PublisherClass.UNSOURCED, licence=Licence.UNKNOWN, retrieved_at=date(2026, 10, 8),
             note="Migrated from the contractor's exports. Candidate only. Every field must be re-sourced.")

CAT_MAP = {
    "frame": "frame", "motor": "motor", "fc_esc_stack": "stack", "receiver": "receiver", "vtx": "vtx", "fpv_camera": "camera",
    "vtx_antenna": "antenna", "propeller": "propeller", "battery": "battery", "buzzer": "misc", "hardware": "misc",
    "payload_light": "misc", "gps": "gps", "radio": "radio", "goggles": "goggles", "flight_controller": "flight_controller",
    "esc": "esc", "tether": "fibre_kit", "compute": "compute",
}
PREFIX = {"frame": "FRM", "motor": "MOT", "stack": "STK", "receiver": "RX", "vtx": "VTX", "camera": "CAM", "antenna": "ANT",
          "propeller": "PRP", "battery": "BAT", "misc": "MSC", "gps": "GPS", "radio": "RAD", "goggles": "GOG",
          "flight_controller": "FC", "esc": "ESC", "fibre_kit": "FIB", "compute": "CMP"}


def rf_id(category: str, brand: str, mpn: str) -> str:
    h = hashlib.sha1(f"{brand}|{mpn}".lower().encode()).hexdigest()[:8].upper()
    return f"RF-{PREFIX[category]}-{h}"


def _num(x):
    if x is None:
        return None
    if isinstance(x, (int, float)):
        return float(x)
    m = re.search(r"-?\d+(?:\.\d+)?", str(x))
    return float(m.group()) if m else None


def _stator(s):
    if not s:
        return None, None
    m = re.match(r"(\d+)x(\d+)", str(s))
    return (float(m.group(1)), float(m.group(2))) if m else (None, None)


def convert(c: dict) -> dict | None:
    cat = CAT_MAP.get(c.get("category") or "")
    if cat is None:
        return None
    s = c.get("specs") or {}
    brand = c.get("brand") or (s.get("brand") if isinstance(s, dict) else None) or "unknown"
    mpn = c.get("mpn") or s.get("mpn") or c.get("product_name") or c["cid"]
    out: dict = {"id": rf_id(cat, brand, mpn), "category": cat, "brand": brand, "mpn": mpn, "name": c.get("product_name") or mpn}
    w = _num(s.get("weight_g"))
    if w is not None:
        out["mass_g"] = w
    if cat == "motor":
        out["kv"] = _num(s.get("kv")) or 0.0
        d, l = _stator(s.get("stator"))
        if d:
            out["stator_dia_mm"], out["stator_len_mm"] = d, l
        for k_in, k_out in (("cell_min", "cells_min"), ("cell_max", "cells_max"), ("shaft_mm", "shaft_mm"), ("peak_a", "max_current_a"),
                            ("max_w", "max_power_w"), ("prop_min_in", "prop_min_in"), ("prop_max_in", "prop_max_in")):
            v = _num(s.get(k_in))
            if v is not None:
                out[k_out] = int(v) if k_out in ("cells_min", "cells_max") else v
        if s.get("mount_pattern_mm"):
            out["mount_patterns"] = [str(s["mount_pattern_mm"]).replace(" ", "")]
        if s.get("mount_screw"):
            out["mount_screw"] = s["mount_screw"]
        notes = []
        if s.get("thrust_max_g"):
            notes.append(f"contractor's max thrust figure {s['thrust_max_g']} g (unsourced; source note: {s.get('source', 'none')})")
        if notes:
            out["notes"] = "; ".join(notes)
    elif cat == "propeller":
        out["diameter_in"] = _num(s.get("diameter_in")) or 0.0
        out["pitch_in"] = _num(s.get("pitch")) or 0.0
        out["blades"] = int(_num(s.get("blades")) or 2)
        b = _num(s.get("hub"))
        if b:
            out["bore_mm"] = b
        if w is not None:
            out["mass_g_each"] = w
    elif cat == "battery":
        chem = str(s.get("chemistry") or "LiPo").lower().replace("-", "")
        out["chemistry"] = {"lipo": "lipo", "lihv": "lihv", "liion": "liion"}.get(chem, "lipo")
        out["cells"] = int(_num(s.get("cells")) or 0)
        out["capacity_mah"] = _num(s.get("capacity_mah")) or 0.0
        if s.get("c_rating"):
            out["c_rating_cont"] = _num(s["c_rating"])
        if s.get("connector"):
            out["connector"] = str(s["connector"])
        if s.get("un_class"):
            out["hazmat_class"] = str(s["un_class"])
        if s.get("voltage_nominal_v") and out["cells"]:
            out["v_nom_per_cell"] = round(_num(s["voltage_nominal_v"]) / out["cells"], 2)
    elif cat == "frame":
        out["arms"] = int(_num(s.get("arms")) or 4)
        out["wheelbase_mm"] = _num(s.get("wheelbase_mm")) or 0.0
        out["max_prop_in"] = _num(s.get("prop_max_in")) or 0.0
        if s.get("motor_pattern_mm"):
            out["motor_mount_patterns"] = [str(s["motor_pattern_mm"]).replace(" ", "")]
        if s.get("stack_mount_mm"):
            out["stack_mounts"] = [x.strip() for x in str(s["stack_mount_mm"]).split("/")]
        if s.get("cam_mount_mm"):
            out["camera_width_mm"] = _num(s["cam_mount_mm"])
        if s.get("material"):
            out["material"] = s["material"]
    elif cat == "stack":
        fc = {"id": out["id"].replace("STK", "FC") + "F", "category": "flight_controller", "brand": brand, "mpn": mpn + " FC", "name": out["name"] + " (FC)",
              "mount_mm": s.get("mount_mm"), "mcu": s.get("fc_mcu"), "uarts": int(_num(s.get("uarts")) or 0) or None}
        bec = []
        if s.get("bec_5v_a"):
            bec.append({"voltage_v": 5.0, "current_a": _num(s["bec_5v_a"])})
        if s.get("bec_9v_a"):
            bec.append({"voltage_v": 9.0, "current_a": _num(s["bec_9v_a"])})
        esc = {"id": out["id"].replace("STK", "ESC") + "E", "category": "esc", "brand": brand, "mpn": mpn + " ESC", "name": out["name"] + " (ESC)",
               "channels": 4, "cont_current_a": _num(s.get("esc_a_per_ch")) or 0.0, "cells_min": int(_num(s.get("cell_min")) or 0) or None,
               "cells_max": int(_num(s.get("cell_max")) or 0) or None, "protocols": [s["protocol"]] if s.get("protocol") else [], "mount_mm": s.get("mount_mm"), "bec": bec}
        out["fc"], out["esc"] = {k: v for k, v in fc.items() if v is not None}, {k: v for k, v in esc.items() if v is not None}
    elif cat == "flight_controller":
        out["mcu"] = s.get("fc_mcu")
        fw = str(s.get("firmware") or "")
        out["firmware_support"] = [x.strip().lower() for x in fw.replace("/", ",").split(",") if x.strip()]
        out["uarts"] = int(_num(s.get("uarts")) or 0) or None
        if s.get("offboard") is not None:
            out["offboard_capable"] = bool(s["offboard"])
        for k_in, k_out in (("cell_min", "cells_min"), ("cell_max", "cells_max")):
            v = _num(s.get(k_in))
            if v:
                out[k_out] = int(v)
    elif cat == "esc":
        out["channels"] = 1
        out["cont_current_a"] = _num(s.get("esc_a_per_ch")) or 0.0
        for k_in, k_out in (("cell_min", "cells_min"), ("cell_max", "cells_max")):
            v = _num(s.get(k_in))
            if v:
                out[k_out] = int(v)
        if s.get("protocol"):
            out["protocols"] = [x.strip() for x in str(s["protocol"]).split("/")]
    elif cat == "receiver":
        out["protocol"] = "ELRS" if "expresslrs" in str(s.get("protocol", "")).lower() else str(s.get("protocol") or "unknown")
        band = str(s.get("band") or "2.4GHz")
        out["band_mhz"] = 2400.0 if "2.4" in band else (915.0 if "9" in band else 2400.0)
        if s.get("antenna"):
            out["antenna"] = s["antenna"]
    elif cat == "vtx":
        out["system"] = "analog" if str(s.get("system", "analog")).lower().startswith("analog") else "dji"
        if s.get("power_mw_max"):
            out["power_mw_max"] = _num(s["power_mw_max"])
        if s.get("connector"):
            out["antenna_connector"] = str(s["connector"])
        if s.get("cell_max"):
            out["cells_max"] = int(_num(s["cell_max"]))
    elif cat == "camera":
        out["system"] = "analog" if str(s.get("system", "analog")).lower().startswith("analog") else "dji"
        if s.get("body_mm"):
            out["body_width_mm"] = _num(s["body_mm"])
        if s.get("tvl"):
            out["resolution"] = f"{s['tvl']} TVL"
    elif cat == "antenna":
        out["connector"] = str(s.get("connector") or "unknown")
        out["band_mhz"] = 5800.0
        if s.get("polarisation"):
            out["polarisation"] = s["polarisation"]
    elif cat == "fibre_kit":
        out["length_m"] = _num(s.get("length_m")) or 0.0
        out["spool_mass_g"] = _num(s.get("weight_g")) or 0.0
        if s.get("g_per_m"):
            out["fibre_g_per_m"] = _num(s["g_per_m"])
        out.pop("mass_g", None)
    elif cat == "compute":
        out["power_w_typ"] = _num(s.get("power_w_typ")) or 0.0
        for k in ("tops", "ram_gb", "power_w_max"):
            if s.get(k) is not None:
                out[k] = _num(s[k])
    elif cat == "gps":
        if s.get("constellations"):
            out["constellations"] = [x.strip() for x in str(s["constellations"]).replace("/", ",").split(",")]
    elif cat in ("misc", "radio", "goggles"):
        pass
    # provenance: every spec field unsourced
    skip = {"id", "category", "brand", "mpn", "name", "notes"}
    out["provenance"] = {k: {"source_id": SRC.id, "derivation": Derivation.MIGRATED_UNSOURCED.value, "retrieved_at": SRC.retrieved_at.isoformat()}
                         for k in out if k not in skip}
    out["notes"] = (out.get("notes", "") + f" | migrated from contractor cid {c['cid']}").strip(" |")
    return out


def seller_seeds(c: dict, rf: str) -> list[dict]:
    return [{"component_id": rf, "store": s.get("name"), "url": s.get("url"), "region": s.get("region"), "option": s.get("option"),
             "note": "seed URL from contractor file; price and stock not loaded, re-scrape"} for s in c.get("sellers", []) if s.get("url")]


def run(src_dir: str, out_dir: str) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    comps: dict[str, dict] = {}
    seeds: list[dict] = []
    workshop: list[dict] = []
    for f in sorted(Path(src_dir).glob("*.json")):
        data = json.loads(f.read_text())
        for c in data.get("components", []):
            if not c.get("cid"):
                continue
            d = convert(c)
            if d is None:
                continue
            comps.setdefault(d["id"], d)
            seeds += seller_seeds(c, d["id"])
        for it in data.get("items", []):
            workshop.append({"name": it.get("product_name"), "category": it.get("category"), "priority": it.get("priority"), "qty": it.get("qty"),
                             "sellers": [s.get("url") for s in it.get("sellers", []) if s.get("url")], "source": "contractor workshop list, unsourced"})
    (out / "contractor_v9_unsourced.json").write_text(json.dumps({"source": SRC.model_dump(mode="json"), "components": list(comps.values())}, indent=1))
    (out / "contractor_v9_seller_seeds.json").write_text(json.dumps(seeds, indent=1))
    (out / "contractor_v9_workshop_seed.json").write_text(json.dumps(workshop, indent=1))
    return {"components": len(comps), "seller_seeds": len(seeds), "workshop_items": len(workshop)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    print(run(a.src, a.out))
