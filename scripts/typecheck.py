"""Type-check ratchet for the engine (TST-009).

`mypy rotorforge_engine` reports errors today; this script fails when the count rises above the budget in
`.mypy-budget` at the repo root and `--update` lowers the budget to the current count (it never raises it). The
budget can only go down, so every change either keeps the engine's typing where it is or improves it.

    python scripts/typecheck.py            # check against the budget (CI)
    python scripts/typecheck.py --update   # record a lower count after fixing errors
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUDGET = ROOT / ".mypy-budget"
TARGETS = ["rotorforge_engine"]
ARGS = ["--ignore-missing-imports", "--no-error-summary", "--hide-error-context"]


def count_errors() -> tuple[int, str]:
    proc = subprocess.run([sys.executable, "-m", "mypy", *TARGETS, *ARGS], cwd=ROOT, capture_output=True, text=True)
    out = proc.stdout + proc.stderr
    return len(re.findall(r": error: ", out)), out


def main(argv: list[str]) -> int:
    update = "--update" in argv
    n, out = count_errors()
    budget = int(BUDGET.read_text().strip()) if BUDGET.exists() else None
    if update:
        if budget is None or n < budget:
            BUDGET.write_text(f"{n}\n")
            print(f"mypy errors: {n}; budget set to {n}")
        else:
            print(f"mypy errors: {n}; budget stays {budget} (the budget never rises)")
        return 0
    if budget is None:
        print(f"mypy errors: {n}; no .mypy-budget yet, run with --update to record it")
        return 1
    if n > budget:
        print(out)
        print(f"mypy errors: {n} > budget {budget}: new typing errors were introduced")
        return 1
    print(f"mypy errors: {n} <= budget {budget}")
    if n < budget:
        print("the count fell: run `python scripts/typecheck.py --update` to lower the budget")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
