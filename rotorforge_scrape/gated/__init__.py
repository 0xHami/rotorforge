"""Gated sources (docs/SOURCES.md): what Rotorforge cannot fetch until the owner buys or registers.

A site whose terms are merely silent is not gated: it is read at the robots pacing (docs/ACQUISITION.md, owner's ruling
2026-11-06). Only money, keys and reviewed registrations belong here.

Each `GatedSource` records what the source gives the catalogue, what gates it, which environment variables open the
gate on a machine, the steps only the owner can take, and the checklist items that wait on it. `status()` says which
gates are open here; `require(key)` raises `GatedSourceError` whose message is the to-do list when one is closed.
Nothing in this package pays, logs in or fetches by itself; the fetchers behind each gate are placeholders that name
the checklist item they implement, so the work can start the day the gate opens.

Prices are deliberately absent from the code: the owner reads them on the publisher's page at purchase time
(docs/SOURCES.md says where). The plan names here are what those pages called the offer when the doc was written.
"""
from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass


class GatedSourceError(RuntimeError):
    """The gate for this source is closed on this machine; the message says exactly what the owner has to do."""


@dataclass(frozen=True)
class GatedSource:
    key: str
    name: str
    gives: str  # what the catalogue gains from it
    gate: str  # membership | api_key | affiliate_api | account | permission
    cost_class: str  # a CostClass value (rotorforge_engine.schema.provenance)
    plan: str  # the exact thing to buy, register or ask for; no price here, see docs/SOURCES.md for where to read it
    env_vars: tuple[str, ...]  # every variable must be set for the gate to count as open
    manual_steps: tuple[str, ...]  # what only the owner can do, in order
    blocked_items: tuple[str, ...]  # checklist ids that cannot close until the gate opens
    module: str  # the placeholder module under rotorforge_scrape.gated
    licence: str = "unknown"  # the Licence value records from it carry: its register row's, else unknown (SCR-048)
    notes: str = ""
    register_host: str | None = None  # the access-register row that grants `licence`; None: no row of its own, the records take their page's row

    def missing(self, env: Mapping[str, str] | None = None) -> list[str]:
        e = os.environ if env is None else env
        return [v for v in self.env_vars if not e.get(v)]

    def configured(self, env: Mapping[str, str] | None = None) -> bool:
        return not self.missing(env)

    def todo(self, env: Mapping[str, str] | None = None) -> str:
        lines = [f"{self.name} is gated ({self.gate}, cost class {self.cost_class}).", f"Plan: {self.plan}.",
                 "Steps for the owner:"] + [f"  {i}. {s}" for i, s in enumerate(self.manual_steps, 1)]
        miss = self.missing(env)
        if miss:
            lines.append("Environment variables still unset on this machine: " + ", ".join(miss) + ".")
        lines.append("Checklist items waiting on it: " + ", ".join(self.blocked_items) + ". See docs/SOURCES.md.")
        return "\n".join(lines)


REGISTRY: tuple[GatedSource, ...] = (
    GatedSource(
        key="ecalc", name="eCalc xcopterCalc database", module="ecalc",
        gives="motor KV, no-load current, winding resistance, mass and limits for 'over 15,000 predefined components'; battery data; an independent "
              "prediction of hover current and flight time to cross-check the fallback model",
        gate="membership", cost_class="membership", licence="private_use", register_host="ecalc.ch",
        plan="the 'xcopterCalc for multicopters' membership, 12 months, on the owner's own account (the sign-up page prices it in USD without VAT; "
             "the 'eCalc RC Bundle' is not needed); 'for personal use only', does not renew automatically, and 'any misuse or extensive use' "
             "ends it without refund, so the reader is paced and targeted, never a sweep of the whole database",
        env_vars=("ECALC_USER", "ECALC_PASSWORD"),
        manual_steps=("Create an account at https://www.ecalc.ch and buy the membership (the price is on their membership page).",
                      "Put ECALC_USER and ECALC_PASSWORD in the .env of the machine that runs the acquisition layer (never in the repo).",
                      "Open xcopterCalc once by hand, logged in, and confirm the dropdown and field selectors in ecalc.py match the page (they change).",
                      ("Run `python -m rotorforge_scrape.gated status`, then the reader headed once (`ecalc.read_motor_database(out, manufacturers=[...])`: "
                       "it opens Chrome through undetected-chromedriver, waits for your login, and reads only the motors you list); the records carry licence private_use."),
                      "For a public Rotorforge, ask eCalc for a commercial contract first; until then `Catalogue.public_view()` drops these records."),
        blocked_items=("CAT-013",),  # PHY-004 ran on the open gate (2026-11-07): rotorforge_scrape.gated.ecalc_check, rotorforge_engine.calculator_check
        notes="eCalc has no export and no API: the reader (SCR-017, built on the browser interface and tested on a fake calculator page) drives the "
              "calculator UI under the owner's login, one part at a time, politely; the sign-up page's 'extensive use' clause means it refuses to run "
              "without a targeted list of manufacturers or motors, never all 15,000 parts.",
    ),
    GatedSource(
        key="anthropic_api", name="Anthropic API (Claude reading image-only tables)", module="anthropic_api",
        gives="thrust tables and spec blocks that manufacturers publish only as images (T-Motor uav-en pages, many FPV motor pages) "
              "transcribed to numbers with derivation extracted_image, then validated against PDF-parsed tables of the same parts",
        gate="api_key", cost_class="paid_api", licence="unknown",  # a transcribed table carries the licence of the page it came from (the T-Motor rows: unknown)
        plan="an API key from a console.anthropic.com organisation with billing or prepaid credit (pay as you go, no subscription tier); "
             "nothing named vision exists in the console to pick or enable: every current Claude model reads images and the harness "
             "names the model itself (ROTORFORGE_IMAGE_TABLE_MODEL, default claude-sonnet-5-5)",
        env_vars=("ANTHROPIC_API_KEY",),
        manual_steps=(("Create an API key at console.anthropic.com (Settings, API keys) under an organisation with billing or prepaid credit; "
                       "do not look for a vision model or setting, none exists: the code picks the model."),
                      "Export ANTHROPIC_API_KEY on the acquisition machine (and ROTORFORGE_IMAGE_TABLE_MODEL to pin the model that reads the images).",
                      ("Before a new publisher's pictures are read, run the harness on a few of its pages that also exist as parsed tables: "
                       "`python -m rotorforge_scrape.gated validate-images --images <dir> --pdf-candidates <dir>`; the acceptance is 98 percent of cells within 2 percent "
                       "(T-Motor uav-en is not validated yet: one picture of seven has a parsed table to compare and the run needs three, CAT-012).")),
        blocked_items=(),  # CAT-012 waits on parsed tables to compare, not on the key; a closed gate holds the picture-only records of a nightly run with the reason in the report
        notes="The LLM never enters the engine; it only transcribes a picture of numbers into numbers, with a wider uncertainty band. "
              "Adapters with `table_images` (tmotor_uav) hold their picture-only records while the key is unset.",
    ),
    GatedSource(
        key="keepa", name="Keepa product data API (the Amazon listing route; Amazon retired its own PA-API 5 in 2026)", module="amazon",
        gives="current and historical Amazon prices and availability by ASIN for the listing layer (never specs; never a browser at amazon.com)",
        gate="api_key", cost_class="paid_api", licence="unknown", register_host="amazon.com",  # the amazon.com row's: no grant is quoted for the listing data
        plan="a Keepa API subscription (sold as tokens per minute; the smallest plan covers a nightly refresh of a few thousand ASINs)",
        env_vars=("KEEPA_API_KEY",),
        manual_steps=("Create a Keepa account, subscribe to the API plan on keepa.com (the prices are on their API page).",
                      "Export KEEPA_API_KEY on the acquisition machine.",
                      "Record the plan and its tokens per minute in docs/SOURCES.md so the refresh cadence stays inside it."),
        blocked_items=("SCR-024",),
    ),
    GatedSource(
        key="aliexpress", name="AliExpress Affiliate API (open platform)", module="aliexpress",
        gives="prices, shipping-to-US flags and ratings of AliExpress listings (listing layer only)",
        gate="affiliate_api", cost_class="account_required", licence="unknown",  # no register row and no quoted grant for the listing data
        plan="an AliExpress Affiliate (Portals) account and an app on the AliExpress open platform, which gives an app key and secret "
             "plus a tracking id; free, but the application is reviewed by hand",
        env_vars=("ALIEXPRESS_APP_KEY", "ALIEXPRESS_APP_SECRET", "ALIEXPRESS_TRACKING_ID"),
        manual_steps=("Register at portals.aliexpress.com, then create an application at open.aliexpress.com and wait for approval.",
                      "Export the three variables on the acquisition machine.",
                      "The API only returns affiliate-eligible items; items outside it stay 'unpriced' rather than being guessed."),
        blocked_items=("SCR-024",),
    ),
)

BY_KEY: dict[str, GatedSource] = {g.key: g for g in REGISTRY}


def get(key: str) -> GatedSource:
    try:
        return BY_KEY[key]
    except KeyError:
        raise KeyError(f"unknown gated source '{key}'; known: {', '.join(BY_KEY)}") from None


def require(key: str, env: Mapping[str, str] | None = None) -> GatedSource:
    """The source when its gate is open on this machine; otherwise GatedSourceError carrying the owner's to-do list."""
    g = get(key)
    if not g.configured(env):
        raise GatedSourceError(g.todo(env))
    return g


def status(env: Mapping[str, str] | None = None) -> list[dict]:
    """One row per gated source: whether it is open here, which variables are missing, what waits on it."""
    return [{"key": g.key, "name": g.name, "gate": g.gate, "cost_class": g.cost_class, "configured": g.configured(env),
             "missing_env": g.missing(env), "blocked_items": list(g.blocked_items), "module": f"rotorforge_scrape.gated.{g.module}"} for g in REGISTRY]


def blocked_items(env: Mapping[str, str] | None = None) -> dict[str, list[str]]:
    """Checklist id -> the gated sources still closed that it waits on (empty when every gate is open)."""
    out: dict[str, list[str]] = {}
    for g in REGISTRY:
        if not g.configured(env):
            for item in g.blocked_items:
                out.setdefault(item, []).append(g.key)
    return out


__all__ = ["BY_KEY", "REGISTRY", "GatedSource", "GatedSourceError", "blocked_items", "get", "require", "status"]
