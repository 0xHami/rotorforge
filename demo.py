"""Run the acceptance scenarios and print the results.

    python demo.py                                   # synthetic fixture (tests/fixtures)
    python demo.py --catalogue catalog_data/sourced  # the real catalogue, once populated (M2)
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "tests" / "fixtures"))
from synthetic_catalogue import synthetic_catalogue  # noqa: E402

from rotorforge_engine import Catalogue, Engine, Policy, RequirementSet  # noqa: E402
from rotorforge_engine.outputs import explain_build, explain_refusal, html_page, scene_from_build  # noqa: E402
from rotorforge_engine.schema import Build  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--catalogue", help="directory of a sourced catalogue; default: the synthetic test fixture")
ap.add_argument("--policy", default="catalog_data/policy/default.json")
args = ap.parse_args()
cat = Catalogue.load_dir(args.catalogue) if args.catalogue else synthetic_catalogue()
print("catalogue:", "SYNTHETIC FIXTURE (not real parts)" if not args.catalogue else args.catalogue, "|", cat.stats()["components"], "components")
eng = Engine(cat, Policy.load(args.policy) if Path(args.policy).exists() else Policy())
SCENARIOS = {
    "3-inch trainer": dict(control_system="radio_fpv", prop_size_in=3, wind="calm"),
    "5-inch trainer, cheapest": dict(control_system="radio_fpv", prop_size_in=5, wind="calm", objective="cheap"),
    "7-inch long range, 10 km": dict(control_system="radio_fpv", prop_size_in=7, wind="calm", range_km=10),
    "fibre, human pilot, 3 kg, 10 km": dict(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate"),
    "fibre, AI ground station, 3 kg, 10 km": dict(control_system="fibre_ai_ground", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate"),
    "autonomous, no payload, 1 km, 15 min": dict(control_system="autonomous_onboard", range_km=1, endurance_min=15, wind="moderate"),
    "autonomous, 2 kg, 12 km": dict(control_system="autonomous_onboard", payload_kg=2, range_km=12, wind="moderate"),
    "fibre, 5 kg, 15 km": dict(control_system="fibre_human", payload_kg=5, range_km=15, fibre_length_km=20, wind="moderate"),
    "3-inch asked to carry 1 kg": dict(control_system="radio_fpv", payload_kg=1, prop_size_in=3, wind="calm"),
    "cargo in strong wind": dict(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="strong"),
    "budget $800 for the cargo platform": dict(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, budget_usd=800),
    "cargo in strong wind, 'minimal' margin profile (expendable one-way)": dict(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="strong", margin_profile="minimal"),
    "single-flight transit delivery: 3 kg, 10 km at 60 km/h, quad, reusable=no, no precision landing": dict(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate", layout="quad", design_life_flights=1, hover_share=0.05, precision_landing=False, cruise_speed_kmh=60),
    "fibre quad, 3 kg, 10 km, user overrides (derate 0.85, TWR floor 1.6)": dict(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate", layout="quad", margin_overrides={"thrust_derate": 0.85, "min_twr_moderate": 1.6}),
}
for name, kw in SCENARIOS.items():
    req = RequirementSet(**kw)
    r = eng.build(req)
    print(f"\n=== {name}")
    if isinstance(r, Build):
        print(explain_build(r))
        print("parts: " + "; ".join(f"{p.role}: {p.name}" for p in r.parts if p.bucket == "aircraft"))
        if name.startswith("fibre, human"):
            Path("visual_demo.html").write_text(html_page(scene_from_build(r, req, cat)))
            print("(3D visual written to visual_demo.html)")
    else:
        print(explain_refusal(r))
