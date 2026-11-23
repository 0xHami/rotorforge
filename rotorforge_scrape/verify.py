"""Provenance re-verification (CAT-042): every field of a catalogue checked against the source its provenance names.

Offline (the default; no request is made): for each component and each field that carries provenance, the source's URL and
the read date lead to one saved capture: the capture a candidates record names by sha256 (the record's own `capture` when it
is of the source's URL, or, for a promoted record that carries none, the candidates file in `CANDIDATES_DIR` that read the
same source on the same date), else the capture store's capture of that URL fetched on the read date (the newest of that
day), else the newest one before it, and the result says so. The capture is parsed again by the source's adapter exactly as
`jobs.reparse` parses it (the frontier entry read at that URL as it stands, its own or the one whose `spec_url` the URL is;
the register row as it stands; the entry's hold and the held rules; `parse_many` or `parse_specs`); a URL no frontier holds
is asked about the record's own category and MPN. Every field is compared: verified (equal), different (both values),
absent from the re-parse, or no capture; a capture from which the adapter gives no record of the part is `not_reparsed`,
with the reason: the gate that stopped the re-parse, or everything the parser said (its holds and errors, the candidates the
engine cannot file; on a page split into parts, all of the page's, whether or not it gives other parts). A calculator readout
(derivation `read_calculator`) leaves no page to re-parse and a computed field is printed nowhere, so both are verified
through their inputs, and the result says which inputs and how they fared; a computed field whose `derived_from` quotes the
page's own statements verifies only when its re-parse works the same value out from the same `derived_from`.

Online (`online=True`): each source is read again on its own route through the register, robots and pacing: a Shopify product
through its store's `products.json` (the structured route) before its page, a page of a browser-route source through
`jobs.browser_fetch`, everything else through `HttpFetcher` with a conditional GET from the stored capture's headers. Every
redirect and every navigation of a browser page passes the same checks before it is requested (SCR-049); one they refuse, or a
redirect they cannot follow, leaves the source not read again with the reason, and a body a redirect found on a host that does
not speak for the source's publisher is kept as it came and never compared. The new body is saved as every fetch saves it; the
same sha256 (or a 304) is unchanged, a new body is re-parsed, and either way every field is compared with today's date; a 404
or 410 is gone (on the HTTP routes: `jobs.browser_fetch` records 200 for every page the browser renders, so on the browser
route a page that is gone reads as absent or not re-parsed); a block stops the host that served it for the rest of the run and
is reported, never fought. A page the browser gives nothing for (a reset connection, a page-load timeout) is a request that got
no response, as on HTTP: not read again, and counted by the pacer, so at `max_network_failures` in a row the host sits out the
rest of the run; a browser that cannot start leaves the browser route unread for the run, is tried once, and the report says
why. A request that fails otherwise (requests raising past a response) leaves its source not read again with the reason, and
is logged and counted among the run's requests (never retried, never charged to the host); on `products.json` such a request,
a JavaScript-only shell or a body that is not a products.json page leaves the product page to be read. Nothing a source
answers stops the run. Online runs are acquisition (the orchestrator's, on a KRC machine); the frontier is not changed.

One JSON report per run over a catalogue: `<reports>/provenance_<date>_<catalogue>_<digest>.json`, the catalogue's file or
directory name and the first eight hex digits of the SHA-1 of its resolved path (`_<source>` added under a source filter,
`_online` for an online run), with the counts per source and every field that did not verify. Two catalogues never share a
report; a run again over the same catalogue, filter and mode on the same day replaces that day's report."""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from pydantic import ValidationError

from rotorforge_engine.schema.components import ThrustTable
from rotorforge_engine.schema.provenance import AccessRoute, Derivation

from .access import AccessDenied
from .adapters import REGISTRY, adapters_for_host
from .adapters.base import SourceAdapter, same_brand, url_handle
from .browser import Blocked, EmptyShell
from .capture import EXT, Capture, CaptureStore, capture_host, redirect_note
from .discovery import kind_for_url
from .frontier import Frontier, FrontierRecord, frontier_sources
from .http import FetchResult, NetworkError, RedirectError, RequestFailed, RobotsDisallowed, describe

# `_parse_capture` is the parser step `refresh_specs` and `reparse` share, `_spec_url` the URL they read a frontier entry at and
# `served_capture` the register rows and the host a saved body is read under; the verifier re-parses through them so it gives what they give
from .jobs import CAPTURE_FIELDS, PICTURES_HELD, SHOPIFY_PAGE_SIZE, Runtime, _own_hosts, _parse_capture, _spec_url, browser_fetch, name_record, runtime, served_capture, table_picture_urls
from .pacing import HostBlocked, PacingError
from .platforms import shopify_products, shopify_products_url
from .robots import host_of
from .settings import ScrapeSettings

# one verdict per field
VERIFIED = "verified"  # the source gives the same value
DIFFERENT = "different"  # the source gives another value (both are reported)
ABSENT = "absent"  # the capture re-parses, the field does not come back
NO_CAPTURE = "no_capture"  # no saved capture of the source on or before the read date
NOT_REPARSED = "not_reparsed"  # a capture is there, the adapter gives no record of the part from it (the note says why)
UNKNOWN_SOURCE = "unknown_source"  # the provenance names a source id the catalogue does not carry, or a source without a URL
INPUT_NOT_VERIFIED = "input_not_verified"  # a computed or calculator field one of whose inputs did not verify
NO_INPUTS = "no_inputs"  # a calculator readout whose record holds no input read from a document
NOT_A_FIELD = "not_a_field"  # the provenance names a field the component's category does not carry: nothing is served to check
GONE = "gone"  # online: the source answers 404 or 410
BLOCKED = "blocked"  # online: a 403, CAPTCHA or challenge stopped the host
NOT_REREAD = "not_reread"  # online: refused by the register or robots, no response (from the browser too), paused, an error status, an adapter not built, no browser

READ_CALCULATOR = Derivation.READ_CALCULATOR.value
COMPUTED = Derivation.COMPUTED.value
# the field of the key by which a calculator entry joins a manufacturer motor (brand, the MPN's size code, KV: calc_match) that a
# record holds as a value; brand and MPN name the record itself
CALCULATOR_KEY_FIELDS = ("kv",)
# the content type of a capture file the store's index does not list, from its extension (the store's own table read backwards)
CONTENT_TYPE_OF_EXT = {ext: ct for ct, ext in reversed(list(EXT.items()))}
UNFILED = "the re-parse gives candidates the catalogue cannot file: "  # then each one's brand, MPN, category and the reason
HELD_BY_PARSER = "held by the parser: "  # then each candidate the parser held on a page it splits into parts: the URL read and the reason


def _host(url: str) -> str:
    """The capture store's directory name for a URL's host (as `CaptureStore.save` names it)."""
    return capture_host(url)


def _day(stamp: object) -> str:
    return str(stamp or "")[:10]


# ----------------------------------------------------------------------------- the catalogue as written
@dataclass
class Records:
    """A catalogue directory (`sources.json` with `components.json` or `components/*.json`) or a candidates file, as the raw
    dicts the files hold: the verifier checks what the file says, without the schema's defaults or its refusals."""

    path: Path
    sources: dict[str, dict]
    components: list[dict]


def load_records(path: str | Path) -> Records:
    """The sources (by id) and the component dicts of a catalogue directory or a candidates file (either format, as
    `read_candidates` reads it). Assumes JSON files; raises OSError or ValueError for a path that is neither."""
    p = Path(path)
    sources: list = []
    components: list = []
    if p.is_dir():
        if (p / "sources.json").is_file():
            sources = json.loads((p / "sources.json").read_text())
        files = ([p / "components.json"] if (p / "components.json").is_file() else []) + sorted((p / "components").glob("*.json"))
        for f in files:
            components += json.loads(f.read_text())
    else:
        data = json.loads(p.read_text())
        if isinstance(data, list):
            components = data
            sources = [d["source"] for d in data if isinstance(d, dict) and isinstance(d.get("source"), dict)]
        else:
            components = list(data.get("components", []))
            sources = list(data.get("sources", [])) + ([data["source"]] if isinstance(data.get("source"), dict) else [])
    return Records(p, {s["id"]: s for s in sources if isinstance(s, dict) and s.get("id")}, [c for c in components if isinstance(c, dict)])


def _claims(comp: Mapping) -> list[tuple[str, dict]]:
    """(field, provenance) for every field the record sources; the thrust tables once per source their tables cite (a merged
    record keeps one provenance for the key and each table's own)."""
    prov = comp.get("provenance") or {}
    out = [(k, dict(p)) for k, p in prov.items() if k != "thrust_tables" and isinstance(p, Mapping)]
    tables: dict[str, dict] = {}
    top = prov.get("thrust_tables")
    if isinstance(top, Mapping) and top.get("source_id"):
        tables[str(top["source_id"])] = dict(top)
    for t in comp.get("thrust_tables") or []:
        p = t.get("provenance") if isinstance(t, Mapping) else None
        if isinstance(p, Mapping) and p.get("source_id") and str(p["source_id"]) not in tables:
            tables[str(p["source_id"])] = dict(p)
    return out + [("thrust_tables", p) for p in tables.values()]


def _table_source(t: Mapping, comp: Mapping) -> str | None:
    p = t.get("provenance") if isinstance(t.get("provenance"), Mapping) else (comp.get("provenance") or {}).get("thrust_tables")
    return str(p.get("source_id")) if isinstance(p, Mapping) and p.get("source_id") else None


# ----------------------------------------------------------------------------- finding the capture
def capture_ledger(candidates_dir: str | Path, served: Callable[[Mapping], Iterable[str]] | None = None) -> dict[tuple[str, str], list[dict]]:
    """(source id, read date) -> the captures the candidates files in `candidates_dir` name for that source and date: each
    record's `capture` (url, sha256, path, fetched_at) under every source id of its provenance whose URL is the capture's, or
    one of the URLs that served the capture's body (`served`, `CaptureFinder.served_urls`), or the URL the record's own note of
    the redirect names (`capture.redirect_note`): a redirected request's record names the URL that served it, its capture the
    URL asked (SCR-049). A promoted record keeps no capture of its own; the candidates
    file it was promoted from names it. Files are read in name order (the job files carry their timestamp), so a later file's
    entry comes later. A file that is not a candidates file is skipped."""
    out: dict[tuple[str, str], list[dict]] = {}
    d = Path(candidates_dir)
    if not d.is_dir():
        return out
    for f in sorted(d.glob("*.json")):
        try:
            recs = load_records(f)
        except (OSError, ValueError):
            continue
        for comp in recs.components:
            cap = comp.get("capture")
            if not isinstance(cap, Mapping) or not cap.get("sha256") or not cap.get("url"):
                continue
            urls = {cap["url"], *(served(cap) if served is not None else ())}
            for _field, p in _claims(comp):
                src = recs.sources.get(str(p.get("source_id")))
                key = (str(p.get("source_id")), _day(cap.get("fetched_at")))
                if src is not None and (src.get("url") in urls or _notes_redirect(comp, cap["url"], src.get("url"))) and not any(e.get("sha256") == cap["sha256"] and e.get("component") == comp.get("id") for e in out.get(key, [])):
                    out.setdefault(key, []).append({**cap, "component": comp.get("id")})
    return out


def _notes_redirect(comp: Mapping, asked: object, final: object) -> bool:
    """Whether a candidates record notes that its body came from a request of `asked` that ended at `final` (`redirect_note`)."""
    return bool(asked) and bool(final) and redirect_note(str(asked), str(final)) in str(comp.get("notes") or "")


def _served_url(row: Mapping) -> str:
    """The URL whose response an index line's body is: where its redirected request ended (`x-final-url`), else its URL."""
    return str((row.get("headers") or {}).get("x-final-url") or row.get("url") or "")


@dataclass
class Found:
    """The capture a field is checked against, how it was found ("sha256", "read date", "before the read date"), or why there is none."""

    capture: Capture | None
    how: str | None = None
    note: str | None = None

    def describe(self) -> dict | None:
        if self.capture is None:
            return None
        return {"sha256": self.capture.sha256, "fetched_at": self.capture.fetched_at, "how": self.how}


def _usable(row: Mapping) -> bool:
    """A body that came back below HTTP 400, never the evidence kept of a block (as `jobs.newest_captures` reads the index)."""
    return (row.get("status") or 200) < 400 and "x-rotorforge-blocked" not in (row.get("headers") or {})


class CaptureFinder:
    """The saved capture a field's provenance names, from the capture store's per-host indexes and the candidates files' ledger.
    A redirected request's capture is filed under the URL asked and names the URL that served it (`x-final-url`), which is the
    URL its record's source names (SCR-049), so a capture is found by the URL that served it as well as by the URL asked."""

    def __init__(self, store: CaptureStore, ledger: Mapping[tuple[str, str], list[dict]] | None = None) -> None:
        self.store = store
        self.ledger = ledger or {}
        self._rows: dict[str, list[dict]] = {}
        self._by_sha: dict[str, list[dict]] | None = None
        self._by_served: dict[str, list[dict]] = {}
        self._hashes: dict[Path, str] = {}

    def rows(self, host: str) -> list[dict]:
        if host not in self._rows:
            self._rows[host] = self.store.index(host)
        return self._rows[host]

    def _index_all(self) -> dict[str, list[dict]]:
        """Every index line of the store by sha256, and every redirected one by the URL that served it."""
        if self._by_sha is None:
            self._by_sha = {}
            if self.store.raw_dir.is_dir():
                for d in sorted(p for p in self.store.raw_dir.iterdir() if p.is_dir()):
                    for row in self.rows(d.name):
                        self._by_sha.setdefault(str(row.get("sha256")), []).append(row)
                        if _served_url(row) != row.get("url"):
                            self._by_served.setdefault(_served_url(row), []).append(row)
        return self._by_sha

    def by_sha(self, sha: str) -> list[dict]:
        return self._index_all().get(sha, [])

    def by_served(self, url: str) -> list[dict]:
        """The index lines of redirected requests that ended at `url`, on whatever host the URL asked was filed under."""
        self._index_all()
        return list(self._by_served.get(url, []))

    def served_urls(self, cap: Mapping) -> set[str]:
        """The URLs that served a candidates record's capture (url, sha256): its index lines of that body under that URL, each
        read for where its request ended."""
        return {_served_url(r) for r in self.by_sha(str(cap.get("sha256") or "")) if r.get("url") == cap.get("url")}

    def resolve(self, path: object, host: str) -> Path | None:
        """The file the index or a candidates file names, looked up by its name under the host's directory of this store only. A
        path elsewhere on the machine (another copy of the raw directory) is never read: the store the run is given is the evidence."""
        if not path:
            return None
        cand = self.store.raw_dir / host / Path(str(path)).name
        return cand if cand.is_file() else None

    def sha256_of(self, path: Path) -> str:
        if path not in self._hashes:
            self._hashes[path] = hashlib.sha256(path.read_bytes()).hexdigest()
        return self._hashes[path]

    @staticmethod
    def _capture(row: Mapping, path: Path) -> Capture:
        return Capture(**{**{k: v for k, v in row.items() if k in CAPTURE_FIELDS}, "path": str(path)})

    def named(self, comp: Mapping, source_id: str, url: str, read_on: str) -> dict | None:
        """The capture a candidates record names for this source: the record's own `capture` when it is of the source's URL, of
        a request that ended there by the store's index (`served_urls`) or by the record's own note of the redirect
        (`capture.redirect_note`, which stands when the index line is gone), else the ledger's entry for the source and the read
        date (an entry of the same component id first, else the newest file's)."""
        own = comp.get("capture")
        if isinstance(own, Mapping) and own.get("sha256") and (own.get("url") == url or url in self.served_urls(own) or _notes_redirect(comp, own.get("url"), url)):
            return dict(own)
        entries = self.ledger.get((source_id, read_on)) or []
        pick = [e for e in entries if e.get("component") == comp.get("id")] or entries
        return dict(pick[-1]) if pick else None

    def find(self, url: str, read_on: str | None, named: Mapping | None = None) -> Found:
        """The capture by the sha256 a record names (an index line of that body: one the source's URL served first, the URL asked
        or the end of a redirect, then one asked at the URL, then the line of the read date, then the newest on or before it, then
        any; else the file the record names when its bytes hash to it); else the index's capture of the URL fetched on the read
        date (the newest of that day), else the newest before it (the note says so), a line filed under the URL or a redirected
        request's that ended there; else none, with the reason. A redirected request's line is kept as it is filed, under the
        URL asked with the URL that served it, so it is re-parsed as `jobs.reparse` parses it; another URL's line of the same
        body is read as the source's URL."""
        host = _host(url)
        notes: list[str] = []
        sha = str((named or {}).get("sha256") or "")
        if sha:

            def rank(r: Mapping) -> tuple:
                day = _day(r.get("fetched_at"))
                return _served_url(r) == url, r.get("url") == url, day == read_on, not read_on or day <= read_on, str(r.get("fetched_at") or "")

            rows = sorted((r for r in self.by_sha(sha) if _usable(r)), key=rank, reverse=True)
            for r in rows:
                p = self.resolve(r.get("path"), str(r.get("host") or host))
                if p is not None:
                    as_filed = r.get("url") == url or _served_url(r) == url
                    return Found(self._capture(r if as_filed else {**r, "url": url}, p), "sha256")
            filed = str((named or {}).get("url") or url)
            p = self.resolve((named or {}).get("path"), _host(filed))
            if p is not None and self.sha256_of(p) == sha:
                ct = CONTENT_TYPE_OF_EXT.get(p.suffix.lstrip(".").lower(), "application/octet-stream")
                served = {"x-final-url": url} if filed != url else {}  # the record names `url` as where its request ended
                cap = Capture(sha, str(p), filed, _host(filed), str((named or {}).get("fetched_at") or read_on or ""), None, ct, served, size=p.stat().st_size)
                return Found(cap, "sha256", f"the capture file {p.name} is in no index of the store; the candidates file names it by its sha256")
            notes.append(f"the capture the record names (sha256 {sha[:12]}) is not in the store")
        lines = [r for r in self.rows(host) if r.get("url") == url] + [r for r in self.by_served(url) if r.get("url") != url]
        rows = sorted((r for r in lines if _usable(r)), key=lambda r: str(r.get("fetched_at") or ""))
        if not rows:
            notes.append(f"the store holds no capture of {url}")
            return Found(None, note="; ".join(notes))
        def best(group: list[dict]) -> dict:  # of the newest day, the newest line the URL itself served, else the newest line
            return max(group, key=lambda r: (_day(r.get("fetched_at")), _served_url(r) == url, str(r.get("fetched_at") or "")))

        if read_on:
            same = [r for r in rows if _day(r.get("fetched_at")) == read_on]
            before = [r for r in rows if _day(r.get("fetched_at")) < read_on]
            pick, how = (best(same), "read date") if same else (best(before), "before the read date") if before else (None, None)
        else:
            pick, how = best(rows), "newest"
        if pick is None:
            notes.append(f"no capture of {url} on or before the read date {read_on}; the store's first is of {_day(rows[0].get('fetched_at'))}")
            return Found(None, note="; ".join(notes))
        p = self.resolve(pick.get("path"), str(pick.get("host") or host))
        if p is None:
            notes.append(f"the capture of {_day(pick.get('fetched_at'))} (sha256 {str(pick.get('sha256'))[:12]}) is indexed but its file is missing")
            return Found(None, note="; ".join(notes))
        if how == "before the read date":
            notes.append(f"no capture of the read date {read_on}; the newest before it, of {_day(pick.get('fetched_at'))}, is used")
        elif how == "newest":
            notes.append("the provenance states no read date; the newest capture is used")
        return Found(self._capture(pick, p), how, "; ".join(notes) or None)


# ----------------------------------------------------------------------------- which adapter re-parses a source
class SourceIndex:
    """Which adapter re-parses a URL: the source whose frontier holds it (a linked datasheet on a CDN is filed under its maker),
    else the one non-store adapter whose hosts or file hosts claim the URL's host; when several do, the one whose publisher is
    the source's, then the one whose brand is the record's. Never a guess: several left, or none, is said. A frontier holds a
    URL as its entry's own, or as the URL the spec refresh reads the entry at (`jobs._spec_url`: a product page at its adapter's
    `spec_url`, GitBook's <path>.md), which is the URL its capture and its candidates' source carry; an entry of the URL itself
    comes first."""

    def __init__(self, frontier_dir: str | Path) -> None:
        self.frontiers: dict[str, Frontier] = {}
        self.by_url: dict[str, list[str]] = {}
        self.entries: dict[tuple[str, str], str] = {}  # (adapter, URL read) -> the URL of the frontier entry read there
        for name in frontier_sources(frontier_dir):
            if name in REGISTRY:
                fr = Frontier(frontier_dir, name)
                self.frontiers[name] = fr
                for url in fr.records:
                    self._hold(name, url, url)
                for url, rec in fr.records.items():
                    self._hold(name, _spec_url(REGISTRY[name], rec), url)

    def _hold(self, name: str, read: str, entry: str) -> None:
        if name not in self.by_url.get(read, []):
            self.by_url.setdefault(read, []).append(name)
        self.entries.setdefault((name, read), entry)

    def adapter(self, url: str, publisher: str | None, brand: str | None) -> tuple[SourceAdapter | None, str | None]:
        names = self.by_url.get(url, [])
        found = [REGISTRY[n] for n in names] if names else [a for a in adapters_for_host(url) if a.kind != "store"]
        if len(found) > 1 and publisher:
            found = [a for a in found if same_brand(a.publisher, publisher)] or found
        if len(found) > 1 and brand:
            found = [a for a in found if a.brand and same_brand(a.brand, brand)] or found
        if len(found) == 1:
            return found[0], None
        if not found:
            return None, f"no adapter claims {host_of(url)} and no frontier holds the URL"
        return None, f"{host_of(url)} is claimed by {', '.join(sorted(a.name for a in found))}; neither the source's publisher nor the record's brand tells them apart"

    def record(self, a: SourceAdapter, url: str, comp: Mapping) -> FrontierRecord:
        """The frontier entry the re-parse names the part from, as `jobs.reparse` names it: the source's own entry read at the URL,
        as it stands (its URL, kind, parent and meta: the names discovery or the page gave, which a parser that splits a page into
        variants builds their MPNs on; the lines some parsers read, such as the UIUC volume page's; a hold; the variants a linked
        file is read for). A URL no frontier holds is asked about the record's own category, MPN and name."""
        fr = self.frontiers.get(a.name)
        entry = self.entries.get((a.name, url))
        base = fr.records.get(entry) if fr is not None and entry is not None else None
        if base is None:
            return FrontierRecord(a.name, url, kind_for_url(url), meta={"category": comp.get("category"), "mpn": comp.get("mpn"), "title": comp.get("name")})
        return FrontierRecord(a.name, base.url, base.kind, parent_url=base.parent_url, meta=dict(base.meta))


# ----------------------------------------------------------------------------- re-parsing and comparing
@dataclass
class Reparsed:
    """What one capture re-parses to: every candidate it gives (the candidates file's component dicts, by component id) and what the
    parser step said besides, as `jobs.reparse` lists it: the candidates it held (`held`), the errors it reported (`errors`: a parse
    that failed) and the candidates the engine cannot file (`unfiled`). `why` is the reason a gate stopped the re-parse before the
    parser ran (refused by the register, held by the naming or for its table pictures, the picture hook failing, a capture that
    cannot be read), or what the parser said of the one candidate of a `parse_specs` page that gave no record. `one_part` is such a page: one part, named after the record the re-parse was
    asked about, so its only candidate is that part's whatever its id. A page `parse_many` splits gives a part only the record of the
    same id, and the parser's holds and errors there name the page read, not a part: a part it gives no record of is told all of
    them, whether or not other parts are left."""

    records: dict[str, dict]
    why: str | None = None
    one_part: bool = True
    unfiled: list[str] = field(default_factory=list)  # the candidates the engine could not file (no component id), each with the reason
    held: list[str] = field(default_factory=list)  # the candidates the parser held, each '<URL read>: <reason>' (`jobs._parse_capture`'s held list)
    errors: list[str] = field(default_factory=list)  # the errors the parser step reported (`jobs._parse_capture`'s errors)

    def record_of(self, component_id: str) -> dict | None:
        if component_id in self.records:
            return self.records[component_id]
        return next(iter(self.records.values())) if self.one_part and len(self.records) == 1 and not self.unfiled else None

    def said(self) -> list[str]:
        """Everything the parser step said besides the records it gave: its errors, its holds, the candidates the engine cannot file."""
        return [*self.errors, *([HELD_BY_PARSER + "; ".join(self.held)] if self.held else []), *([UNFILED + "; ".join(self.unfiled)] if self.unfiled else [])]

    def why_not(self, component_id: str) -> str:
        if self.why:
            return self.why
        ids = sorted(self.records)
        given = f" (it gives {', '.join(ids)})" if 0 < len(ids) <= 5 else f" (it gives {len(ids)} records, none of this id)" if ids else ""
        return "; ".join([f"the re-parse gives no record of {component_id}{given}", *self.said()])


def reparse_capture(rt: Runtime, a: SourceAdapter, rec: FrontierRecord, cap: Capture, content: bytes) -> Reparsed:
    """One capture through the adapter exactly as `jobs.reparse` parses it: the register rows as they stand, of the URL asked and
    of the host that served the body (`jobs.served_capture`: a host refused since gives nothing, and a body a redirect found on a
    host that does not speak for the adapter's publisher is held, SCR-049), the part named by the frontier entry (a redirected
    page read as the page that served it), a page whose tables are pictures held (each picture is a paid transcription request,
    which only `specs` makes), then `parse_many` or `parse_specs` through `jobs._parse_capture` (the candidates it keeps, under
    the row of the host that served the body). A candidate the engine cannot file (a category without a component id) is left
    out and named with the reason; the run goes on. The parser's holds and errors are kept beside the records, so a part the
    capture gives no record of is told every one of them (`Reparsed.why_not`), never one reason in place of another. No request."""
    out: dict = {"held": [], "errors": [], "named_from_page": 0}
    one_part = getattr(a, "parse_many", None) is None
    try:
        seen = served_capture(rt, a, cap)
    except AccessDenied as e:
        return Reparsed({}, f"refused by the register: {describe(e)}", one_part)
    if seen.foreign:
        return Reparsed({}, f"held: {seen.foreign}", one_part)
    naming = name_record(a, rec, cap.content_type, content, seen.url if seen.url != cap.url else None)
    if naming.held:
        return Reparsed({}, f"held: {naming.held}", one_part)
    try:
        pictures = table_picture_urls(a, rec, cap.content_type, content.decode("utf-8", "replace"), seen.url)
    except Exception as e:
        return Reparsed({}, f"listing the table pictures failed: {describe(e)}", one_part)
    if pictures:
        return Reparsed({}, "held: " + PICTURES_HELD.format(n=len(pictures)), one_part)
    records: dict[str, dict] = {}
    unfiled: list[str] = []
    for c in _parse_capture(a, rec, naming, cap, content, seen.served_rule, pictures, out).kept:
        try:
            records[c.component_id()] = json.loads(json.dumps(c.to_component_dict(), default=str))
        except Exception as e:  # a candidate the engine cannot file (a category without a component id): left out with the reason, the run goes on
            unfiled.append(f"{c.brand} {c.mpn} ({c.category}): {describe(e)}")
    held = [f"{h['url']}: {h['why']}" for h in out["held"]]
    why = None
    if one_part and not records:  # the page's one candidate is the part's own: what the parser said of it is the part's reason, a hold read as a naming hold is
        why = "; ".join([*out["errors"], *(["held: " + "; ".join(str(h["why"]) for h in out["held"])] if out["held"] else []),
                         *([UNFILED + "; ".join(unfiled)] if unfiled else [])]) or None
    return Reparsed(records, why, one_part, unfiled, held, list(out["errors"]))


def _canon(v: Any) -> Any:
    """A value in the form two readings are compared in: numbers as floats, None entries and provenance left out of mappings."""
    if v is None or isinstance(v, (bool, str)):
        return v
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, Mapping):
        return {str(k): _canon(x) for k, x in sorted(v.items(), key=lambda kv: str(kv[0])) if x is not None and k != "provenance"}
    if isinstance(v, (list, tuple)):
        return [_canon(x) for x in v]
    return str(v)


def _table(t: Mapping) -> Any:
    """A thrust table as the schema reads it (its defaults filled, its provenance left out), so a stored table and a re-parsed
    one compare value for value; a table the schema refuses compares as written."""
    try:
        model = ThrustTable.model_validate({**t, "provenance": t.get("provenance") or {"source_id": "-", "derivation": Derivation.STATED.value}})
        return _canon(model.model_dump(mode="json", exclude={"provenance"}))
    except (ValidationError, TypeError, ValueError):
        return _canon({k: v for k, v in t.items() if k != "provenance"})


def _fmt(v: object) -> str:
    return f"{v:g}" if isinstance(v, (int, float)) and not isinstance(v, bool) else str(v)


def _table_label(t: Mapping) -> str:
    size = "x".join(_fmt(t[k]) for k in ("prop_diameter_in", "prop_pitch_in") if t.get(k) is not None)
    return f"{_fmt(t.get('voltage_v'))} V, {size or 'no size'} in, {_fmt(t.get('prop_blades'))} blades, {len(t.get('points') or [])} points"


def compare_tables(stored: Iterable[Mapping], found: Iterable[Mapping]) -> tuple[bool, dict | None, dict | None]:
    """(same, stored side, re-parsed side): the two sets of tables as multisets of schema-read tables; when they differ, each
    side lists its tables the other lacks and gives the first of them in full (the re-parsed one of the same voltage and size
    as the first stored one when there is such)."""
    a, b = [_table(t) for t in stored], [_table(t) for t in found]

    def key(t: Any) -> str:
        return json.dumps(t, sort_keys=True)

    def unmatched(mine: list, theirs: list) -> list:
        left = Counter(map(key, theirs))
        out = []
        for t in mine:
            if left[key(t)]:
                left[key(t)] -= 1
            else:
                out.append(t)
        return out

    if Counter(map(key, a)) == Counter(map(key, b)):
        return True, None, None
    only_a, only_b = unmatched(a, b), unmatched(b, a)

    def size(t: Any) -> tuple | None:
        return (t.get("voltage_v"), t.get("prop_diameter_in"), t.get("prop_pitch_in"), t.get("prop_blades")) if isinstance(t, Mapping) else None

    first = only_a[0] if only_a else None
    twin = next((t for t in only_b if first is not None and size(t) == size(first)), only_b[0] if only_b else None)
    return (False, {"tables": len(a), "not_in_the_reparse": [_table_label(t) for t in only_a], "first": first},
            {"tables": len(b), "not_stored": [_table_label(t) for t in only_b], "first": twin})


# ----------------------------------------------------------------------------- one verdict per field
@dataclass
class FieldCheck:
    """One field's verdict: what the catalogue holds, what its source gives, which capture, and why."""

    component: str
    brand: str | None
    mpn: str | None
    field: str
    source_id: str | None
    url: str | None
    source: str  # the adapter that re-parses the source, else the URL's host
    derivation: str | None
    read_on: str | None
    status: str = NO_CAPTURE
    stored: Any = None
    found: Any = None
    capture: dict | None = None  # sha256, fetched_at and how it was found
    checked_on: str | None = None  # the date of the body compared: the capture's, or today's on an online re-read
    via: str = "reparse"  # "reparse", "inputs"
    derived_from: list[str] = field(default_factory=list)
    inputs: dict[str, str] | None = None
    note: str | None = None
    # a computed field the re-parse gives the same value for: the derivation and derived_from the re-parse files it with, which a field
    # computed from the page's statements must match (`_resolve_inputs`); the report shows them only where they differ, as `found`
    reparsed: dict | None = None

    def as_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v is not None and v != [] and k != "reparsed"}

    def add_note(self, text: str | None) -> None:
        if text:
            self.note = f"{self.note}; {text}" if self.note else text


def _carries(comp: Mapping, field: str) -> bool:
    """Whether the component's category model has `field`; True when the category is unknown, so nothing is hidden."""
    from rotorforge_engine.schema import Category
    from rotorforge_engine.schema.components import CATEGORY_MODEL
    try:
        model = CATEGORY_MODEL[Category(comp.get("category"))]
    except (KeyError, ValueError):
        return True
    return field in model.model_fields


def _compare(fc: FieldCheck, comp: Mapping, parsed: Mapping, checked_on: str | None) -> None:
    """The stored value against the re-parsed record's: equal, different (both kept) or absent; the thrust tables of this source as a set."""
    fc.checked_on = checked_on
    if fc.field == "thrust_tables":
        mine = [t for t in comp.get("thrust_tables") or [] if isinstance(t, Mapping) and _table_source(t, comp) == fc.source_id]
        theirs = parsed.get("thrust_tables") or []
        if not theirs:
            fc.status, fc.stored = ABSENT, {"tables": len(mine), "labels": [_table_label(t) for t in mine]}
            return
        same, s, f = compare_tables(mine, theirs)
        fc.status = VERIFIED if same else DIFFERENT
        if not same:
            fc.stored, fc.found = s, f
        return
    if not _carries(comp, fc.field):
        fc.status, fc.found = NOT_A_FIELD, parsed.get(fc.field)  # e.g. an ESC current read on an AIO flight controller's page
        return
    stored, got = comp.get(fc.field), parsed.get(fc.field)
    if got is None or got == [] or got == {}:
        fc.status, fc.stored = ABSENT, stored
    elif _canon(stored) == _canon(got):
        fc.status = VERIFIED
        if fc.derivation == COMPUTED:
            theirs = (parsed.get("provenance") or {}).get(fc.field) or {}
            fc.reparsed = {"derivation": theirs.get("derivation"), "derived_from": list(theirs.get("derived_from") or [])}
    else:
        fc.status, fc.stored, fc.found = DIFFERENT, stored, got


def _resolve_inputs(checks: list[FieldCheck]) -> None:
    """Computed and calculator fields of one component through their inputs (the fields their provenance derives them from; for a
    calculator readout without any, the join key's KV when the record holds it from a document). A computed field the re-parse
    gives is compared as any other field and its inputs must verify too; one the re-parse does not give verifies when every input
    does (its computation is not run again here). A calculator readout, a calculator's thrust tables included, verifies when every
    input does; with none it is `no_inputs`. The thrust tables as an input verify when every source's tables do. A computed field whose
    `derived_from` quotes the page's statements as well as or instead of field names (a board page's motor outputs less the outputs its
    remark gives an LED, CAT-048) verifies only when its re-parse gives the same value computed from the same `derived_from`, and every
    field it names verifies too: a re-parse that gives the value as stated or from other statements is `different`, both lists kept
    (`stored`, `found`), and one that gives no value leaves the field at the re-parse's own verdict. Each says so in its note."""
    plain = {c.field: c for c in checks if c.field != "thrust_tables" and c.derivation not in (COMPUTED, READ_CALCULATOR)}
    derived = {c.field: c for c in checks if c.field != "thrust_tables" and c.derivation in (COMPUTED, READ_CALCULATOR)}
    tables = [c for c in checks if c.field == "thrust_tables"]
    done: set[str] = set()

    def status_of(name: str, seen: frozenset[str]) -> str:
        if name in plain:
            return plain[name].status
        if name in derived:
            if name not in done:
                if name in seen:
                    return "cyclic inputs"
                settle(derived[name], seen | {name})
            return derived[name].status
        if name == "thrust_tables" and tables:
            return next((t.status for t in tables if t.status != VERIFIED), VERIFIED)
        return "no provenance"

    def settle(c: FieldCheck, seen: frozenset[str]) -> None:
        statements: list[str] = []  # what a computed field derives from that is no field of the record: the page's own statements
        if c.derivation == READ_CALCULATOR:
            inputs = c.derived_from or [k for k in CALCULATOR_KEY_FIELDS if k in plain]
        else:
            inputs = [i for i in c.derived_from if re.fullmatch(r"[a-z][a-z0-9_]*", i)]  # a field's name; anything else is a statement it quotes
            statements = [i for i in c.derived_from if i not in inputs]
        statuses = {i: status_of(i, seen) for i in inputs}
        bad = {i: s for i, s in statuses.items() if s != VERIFIED}
        done.add(c.field)
        if inputs:
            c.inputs = statuses
        if c.derivation == READ_CALCULATOR:
            c.via = "inputs"
            c.found = c.capture = None
            if not inputs:
                c.status = NO_INPUTS
                c.add_note("read from a calculator (derivation read_calculator): its readout leaves no page to re-parse and the record holds no input "
                           "read from a document; the calculator itself is read again only through its gated reader (docs/SOURCES.md)")
                return
            c.status = INPUT_NOT_VERIFIED if bad else VERIFIED
            c.checked_on = next((plain[i].checked_on for i in inputs if i in plain), None)
            joined = "" if c.derived_from else " (the entry joined this part by brand, the MPN's size code and KV: calc_match)"
            c.add_note(f"read from a calculator (derivation read_calculator), whose readout leaves no page to re-parse: checked through its inputs{joined}, "
                       + ", ".join(f"{i} {s}" for i, s in statuses.items()))
            return
        own = c.status  # computed: the re-parse's verdict on the field itself
        listed = ", ".join(f"{i} {s}" for i, s in statuses.items())
        if statements:  # the page's own statements: the re-parse must work the value out from the very same ones
            what = (f"computed from {', '.join(inputs)} and " if inputs else "computed from ") + f"the page's statements {', '.join(repr(s) for s in statements)}"
            theirs = c.reparsed or {}
            given = list(theirs.get("derived_from") or [])
            if bad:
                c.status = INPUT_NOT_VERIFIED
                c.add_note(f"{what} (derivation computed): {listed}; its own re-parse: {own}")
            elif own != VERIFIED:
                c.add_note(f"{what} (derivation computed): its own re-parse gives no such value: {own}" + (f"; {listed}" if inputs else ""))
            elif theirs.get("derivation") != COMPUTED or given != list(c.derived_from):
                c.status, c.stored, c.found = DIFFERENT, {"derived_from": list(c.derived_from)}, {"derivation": theirs.get("derivation"), "derived_from": given}
                how = "computed" if theirs.get("derivation") == COMPUTED else f"as {theirs.get('derivation') or 'no derivation'}"
                c.add_note(f"{what} (derivation computed), but its re-parse gives the value {how} from "
                           + (", ".join(repr(s) for s in given) or "no statement"))
            else:
                c.add_note(f"{what} (derivation computed): its own re-parse gives the value computed from the same statements: {own}"
                           + (f"; {listed}" if inputs else ""))
            return
        if not inputs:
            c.add_note("computed by the adapter from the page's printed values (derivation computed): checked through those inputs, which the re-parse reads "
                       "and computes again")
            return
        if bad:
            c.status = INPUT_NOT_VERIFIED
            c.add_note(f"computed from {', '.join(inputs)} (derivation computed): {listed}; its own re-parse: {own}")
        elif own in (NO_CAPTURE, NOT_REPARSED, ABSENT):
            c.status, c.via = VERIFIED, "inputs"
            c.add_note(f"computed from {', '.join(inputs)} (derivation computed), which verify ({listed}); the computation is not run again here "
                       f"(its own re-parse: {own})")
        else:
            c.add_note(f"computed from {', '.join(inputs)} (derivation computed): {listed}")

    for c in tables:  # a calculator's tables first: their inputs are the record's own fields, and a computed field may list the tables
        if c.derivation == READ_CALCULATOR:
            settle(c, frozenset())
    for c in derived.values():
        if c.field not in done:
            settle(c, frozenset({c.field}))


# ----------------------------------------------------------------------------- the online route
@dataclass
class _ShopifyRead:
    handles: dict[str, str | None] = field(default_factory=dict)
    pages: int = 0
    complete: bool = False
    unavailable: str | None = None


@dataclass
class Reread:
    """What reading a source again gave: "read" (a body, saved), "unchanged" (304), "gone", "blocked" or "failed", with the note;
    `base` is the stored capture whose ETag and Last-Modified made the GET conditional (the body a 304 confirms)."""

    status: str
    result: FetchResult | None = None
    note: str | None = None
    route: str = "http"
    base: Capture | None = None


@dataclass
class Online:
    """One online run's state: the hosts a block stopped, the Shopify catalogues read, one re-read per URL, and why no browser session
    could be started when one could not (the browser route is then not tried again in the run)."""

    max_json_pages: int = 40
    blocked: dict[str, str] = field(default_factory=dict)
    shopify: dict[str, _ShopifyRead] = field(default_factory=dict)
    rereads: dict[str, Reread] = field(default_factory=dict)
    captures_saved: int = 0
    no_browser: str | None = None


def route_of(a: SourceAdapter, url: str) -> str:
    """The route a source is read on: a Shopify product page through `products.json` before the page, a browser-route source's
    product page through the browser, everything else (datasheets and other files included) through plain HTTP."""
    if a.route == AccessRoute.BROWSER and kind_for_url(url) == "product":
        return "browser"
    if a.platform == "shopify" and a.is_product_url(url):
        return "structured, then http"
    return "http"


def _shopify_listed(rt: Runtime, url: str, st: Online, own_hosts: tuple[str, ...] = ()) -> str:
    """The store's `products.json` pages (the structured route), read through the fetcher until they list the product's handle
    (`url_handle`, the URL's last path segment without its query, SCR-047) or end; once per store per run. Returns what they say
    about the product. A block raises (the host that served it stops); a page that could not be read (refused, a redirect the
    checks refuse or cannot follow, no response, an error status, a JavaScript-only shell, a request that failed otherwise, a
    body that is not a products.json page, or one a redirect found on a host that does not speak for the publisher: `own_hosts`,
    the adapter's hosts and file hosts, SCR-049) leaves the product page to say."""
    parts = urlsplit(url)
    base = f"{parts.scheme}://{parts.netloc}/"
    handle = url_handle(url) or ""
    sr = st.shopify.setdefault(parts.netloc, _ShopifyRead())
    while handle not in sr.handles and not sr.complete and sr.unavailable is None and sr.pages < st.max_json_pages:
        page_url = shopify_products_url(base, sr.pages + 1, SHOPIFY_PAGE_SIZE)
        mark = _request_mark(rt, page_url)
        try:
            res = rt.fetcher.fetch(page_url)
        except EmptyShell as e:  # a Blocked that stops nothing: this one answer needs the browser route, so the product page is asked for next
            sr.unavailable = describe(e)
            break
        except (Blocked, HostBlocked):
            raise
        except RequestFailed as e:  # logged by the fetcher (SCR-058); the product page is asked for next
            sr.unavailable = e.error
            break
        except (AccessDenied, RobotsDisallowed, RedirectError, NetworkError, PacingError) as e:  # every request it made is in the fetcher's log
            sr.unavailable = describe(e)
            break
        except Exception as e:  # the request failed otherwise: logged, and the product page is asked for next
            sr.unavailable = _request_failed(rt, page_url, mark, e)
            break
        if res.capture is not None:
            st.captures_saved += 1
        if res.status >= 400 or not res.content:
            sr.unavailable = f"HTTP {res.status}"
            break
        foreign = res.refusal(own_hosts)
        if foreign:  # another publisher's catalogue says nothing of this one's products
            sr.unavailable = foreign
            break
        try:
            products = shopify_products(res.content, base)
            listed = {p.handle: p.updated_at for p in products}
        except Exception as e:  # not JSON, or JSON of another shape than {"products": [{"handle": "...", ...}, ...]}: whatever parsing the body raises
            sr.unavailable = f"not a products.json page ({describe(e)})"
            break
        sr.pages += 1
        sr.handles.update(listed)
        if len(products) < SHOPIFY_PAGE_SIZE:
            sr.complete = True
    if handle in sr.handles:
        return f"products.json lists {handle} (updated_at {sr.handles[handle]})"
    if sr.unavailable:
        return f"products.json was not read ({sr.unavailable})"  # the product page is asked for next; its own outcome follows in the note
    if sr.complete:
        return f"products.json ({len(sr.handles)} products on {sr.pages} pages) does not list {handle}"
    return f"products.json does not list {handle} on its first {sr.pages} pages"


def reread(rt: Runtime, a: SourceAdapter, url: str, stored: Capture | None, st: Online) -> Reread:
    """The source read again on its own route (`route_of`), once per URL per run, through the register, robots and pacing; the
    body saved as every fetch saves it. Every redirect of an HTTP request and every navigation of a browser page passes the same
    checks before it is requested (SCR-049: `HttpFetcher.fetch`, `jobs.browser_fetch`). The stored capture's ETag and
    Last-Modified make the GET conditional. A 404 or 410 is gone, on the browser route too (the page's own status, SCR-055); a
    401, 403, 429, CAPTCHA or challenge stops the host that served it for the rest of the run (never retried, never routed
    around); a JavaScript shell
    needs the browser route and stops nothing; a refusal (of the URL or of a redirect or navigation from it), a redirect that
    cannot be followed through the checks, a body a redirect found on a host that does not speak for the adapter's publisher
    (kept as it came, never compared), a missing response (the browser's own failures included, `_browser_failed`), a request
    that failed otherwise (logged by `_request_failed`), another error status or an adapter not built leaves the source not
    read again. Once no browser session could be started, no page of the browser route is tried again in the run. Nothing a
    source answers stops the run."""
    if url in st.rereads:
        return st.rereads[url]
    host = host_of(url)
    route = route_of(a, url)
    if a.status != "built":
        out = Reread("failed", note=f"the {a.name} adapter is {a.status}, so its source is not read online ({a.note})", route=route)
    elif host in st.blocked:
        out = Reread("blocked", note=f"{host} was stopped earlier in this run: {st.blocked[host]}", route=route)
    elif route == "browser" and st.no_browser:
        out = Reread("failed", note=f"no browser session could be started earlier in this run ({st.no_browser}), so the browser route is not read", route=route)
    else:
        out = _reread_once(rt, a, url, stored, st, route)
    st.rereads[url] = out
    return out


def _reread_once(rt: Runtime, a: SourceAdapter, url: str, stored: Capture | None, st: Online, route: str) -> Reread:
    notes: list[str] = []
    mark: _Mark | None = None  # set just before the page is asked of the fetcher, after products.json: the requests of this page alone
    try:
        if route == "structured, then http":
            notes.append(_shopify_listed(rt, url, st, _own_hosts(a)))
        if route == "browser":
            res = browser_fetch(rt, url, wait_for=a.wait_for)
        else:
            headers = stored.headers if stored is not None else {}
            mark = _request_mark(rt, url)
            res = rt.fetcher.fetch(url, etag=headers.get("etag"), last_modified=headers.get("last-modified"))
    except EmptyShell as e:
        return Reread("failed", note="; ".join([*notes, f"{e}: this page needs the browser route; the host is not stopped"]), route=route)
    except (Blocked, HostBlocked) as e:
        stopped = _stopped_host(e, url)
        st.blocked[stopped] = str(e)
        return Reread("blocked", note="; ".join([*notes, f"{describe(e)}: {stopped} is stopped for the rest of the run; a human decides (docs/ACQUISITION.md)"]), route=route)
    except RequestFailed as e:  # logged by the fetcher, never retried, the host not charged (SCR-058)
        return Reread("failed", note="; ".join([*notes, e.error]), route=route)
    except (AccessDenied, RobotsDisallowed, RedirectError, NetworkError, PacingError) as e:  # every request made is logged; nothing more to charge
        return Reread("failed", note="; ".join([*notes, describe(e)]), route=route)
    except Exception as e:  # past every gate's answer: the browser's own failure, or a request that failed otherwise
        if route == "browser":
            return _browser_failed(rt, url, e, st)
        return Reread("failed", note="; ".join([*notes, _request_failed(rt, url, mark, e) if mark is not None else _first_line(e)]), route=route)
    if res.capture is not None:
        st.captures_saved += 1
    if res.unchanged:
        return Reread("unchanged", res, "; ".join([*notes, f"HTTP 304: unchanged since the capture of {_day(stored.fetched_at) if stored else 'n/a'}"]), route, stored)
    if res.status in (404, 410):
        return Reread("gone", res, "; ".join([*notes, f"HTTP {res.status}"]), route)
    if res.status >= 400 or res.capture is None:
        return Reread("failed", res, "; ".join([*notes, f"HTTP {res.status}"]), route)
    foreign = res.refusal(_own_hosts(a))
    if foreign:  # another publisher's host served it: kept as it came, and nothing of it is read as this source (SCR-049)
        return Reread("failed", res, "; ".join([*notes, foreign]), route)
    return Reread("read", res, "; ".join(notes) or None, route)


def _stopped_host(e: BaseException, url: str) -> str:
    """The host a block stopped: the one that served the block page (`Blocked.url`, where a redirect or the browser ended), else
    the one the pacer holds blocked (`HostBlocked.host`, a redirect target's included), else the host of the URL asked."""
    where = e.url if isinstance(e, Blocked) else None
    if where:
        return host_of(where)
    return (e.host if isinstance(e, PacingError) else None) or host_of(url)


def _first_line(e: BaseException) -> str:
    """`describe(e)` cut to its first line: a browser's error runs on with the session's details and a stack trace (selenium's
    'Message: <error>', then 'Stacktrace:' and a line per frame), and its first line names the failure."""
    lines = [ln.strip() for ln in str(e).splitlines() if ln.strip()]
    return f"{type(e).__name__}: {lines[0]}" if lines else type(e).__name__


@dataclass(frozen=True)
class _Mark:
    """Where the run stood before one URL was asked of the fetcher: the requests the pacer had let out to every host, and the
    length of the fetcher's log."""

    requests: int
    logged: int


def _let_out(rt: Runtime) -> int:
    """The requests the pacer has let out in this run, to every host: a fetch's redirects are requests of their own, each on the
    turn of the host it went to (SCR-049)."""
    return sum(st.requests for st in rt.fetcher.pacer.hosts.values())


def _request_mark(rt: Runtime, url: str) -> _Mark:
    return _Mark(_let_out(rt), len(rt.fetcher.log))


def _request_failed(rt: Runtime, url: str, mark: _Mark, e: BaseException) -> str:
    """A fetch of `url` that raised past every gate's answer and past `RequestFailed` (which `HttpFetcher` logs itself as 'request
    failed', SCR-058): the error's first line. Each request the pacer let out since
    `mark` (the URL's, its retry's and each redirect's, on whatever host) has a line in the fetcher's log (its answer, or its retry
    and its missing response) except the one that raised; that one is logged here as the fetcher logs a request without a
    response, under the URL it went to (the last redirect target logged, else `url`), so the report's `requests` counts it, with
    no pacer charge and no retry. The robots.txt reads the checks made on the way are logged and never paced, so they are not
    counted. A fetch that raised before its request went out (the pacer let none out) or after its answer was logged (saving the
    body failed) adds no line."""
    error = _first_line(e)
    paced = [entry for entry in rt.fetcher.log[mark.logged:] if entry.get("checks") is not False]
    if _let_out(rt) - mark.requests > len(paced):
        hop = next((entry["redirect"] for entry in reversed(paced) if entry.get("redirect")), url)
        rt.fetcher.log.append({"url": hop, "status": None, "action": "request failed", "error": error})
    return error


def _browser_failed(rt: Runtime, url: str, e: Exception, st: Online) -> Reread:
    """The browser's own failure on a page of the browser route: what `jobs.browser_fetch` raises past the register, robots,
    pacing, block and navigation checks (their refusals, and a page whose navigations cannot be held, are the checks' answers:
    `_reread_once`). No session started (`make_browser` found no Chrome it could drive): the browser route is not tried again in
    this run (`Online.no_browser`, named in the report) and no host is charged with it. A session that gave no page in an error
    `browser_fetch` does not read as the driver's (selenium's WebDriverException on a reset connection or a page-load timeout
    comes back from it as a `NetworkError`, counted there): a request that got no response, logged and counted by the pacer as
    the HTTP route counts one, so at `max_network_failures` in a row the host sits out the rest of the run. Never a block: the
    host is not stopped."""
    error = _first_line(e)
    if rt.browser is None:  # `browser_fetch` keeps the session `make_browser` gives; none kept means none started
        st.no_browser = error
        return Reread("failed", note=f"{error}: no browser session could be started, so the browser route is not read in this run", route="browser")
    host = host_of(url)
    paused = rt.fetcher.pacer.network_failure(host, error)
    rt.fetcher.log.append({"url": url, "status": None, "action": "paused" if paused else "network error", "route": "browser", "error": error})
    tail = f"; {host} sits out the rest of this run: {paused}" if paused else ""
    return Reread("failed", note=f"{url}: {error} (the browser gave no page){tail}", route="browser")


# ----------------------------------------------------------------------------- the run
@dataclass
class _Group:
    """The fields of one component that one source and read date give."""

    comp: dict
    source_id: str
    read_on: str | None
    src: dict | None
    url: str | None
    adapter: SourceAdapter | None
    no_adapter: str | None
    checks: list[FieldCheck]

    @property
    def calculator_only(self) -> bool:
        return all(c.derivation == READ_CALCULATOR for c in self.checks)


    def kept(self, source: str | None) -> bool:
        """Under a source filter, the groups whose source the named adapter re-parses."""
        return source is None or (self.adapter is not None and self.adapter.name == source)


def _groups(records: Records, index: SourceIndex) -> list[_Group]:
    """The fields of every component grouped by source and read date (one capture, one re-parse per group), in file order."""
    groups: dict[tuple[int, str, str | None], _Group] = {}
    for n, comp in enumerate(records.components):
        for fname, p in _claims(comp):
            sid = str(p.get("source_id") or "")
            src = records.sources.get(sid)
            read_on = _day(p.get("retrieved_at") or (src or {}).get("retrieved_at")) or None
            key = (n, sid, read_on)
            g = groups.get(key)
            if g is None:
                url = (src or {}).get("url")
                a, why = index.adapter(url, (src or {}).get("publisher"), comp.get("brand")) if url else (None, None)
                g = groups[key] = _Group(comp, sid, read_on, src, url, a, why, [])
            g.checks.append(FieldCheck(str(comp.get("id")), comp.get("brand"), comp.get("mpn"), fname, sid or None, g.url,
                                       g.adapter.name if g.adapter else (host_of(g.url) if g.url else "unknown source"), p.get("derivation"), read_on,
                                       derived_from=[str(x) for x in p.get("derived_from") or []]))
    return list(groups.values())


def _check_group(rt: Runtime, g: _Group, finder: CaptureFinder, index: SourceIndex, cache: dict, st: Online | None) -> None:
    """Every field of one group against its source: the stored capture offline, the source read again online."""
    todo = [c for c in g.checks if c.derivation != READ_CALCULATOR]  # calculator readouts go through their inputs (`_resolve_inputs`)
    if not todo:
        return
    if g.src is None or not g.url:
        why = (f"the provenance names {g.source_id or 'no source'}, which the catalogue's sources do not hold" if g.src is None
               else f"the catalogue's source {g.source_id} names no URL to read it from")
        for c in todo:
            c.status, c.note = UNKNOWN_SOURCE, why
        return
    found = finder.find(g.url, g.read_on, finder.named(g.comp, g.source_id, g.url, g.read_on or ""))
    for c in todo:
        c.capture = found.describe()
        c.add_note(found.note)
    if st is not None:
        _check_online(rt, g, todo, found, index, cache, st)
        return
    if found.capture is None:
        for c in todo:
            c.status = NO_CAPTURE
        return
    _check_body(rt, g, todo, found.capture, index, cache, _day(found.capture.fetched_at))


def _check_body(rt: Runtime, g: _Group, todo: list[FieldCheck], cap: Capture, index: SourceIndex, cache: dict, checked_on: str | None) -> None:
    """The fields against one body: re-parsed once per adapter, body and part, then compared field by field."""
    if g.adapter is None:
        for c in todo:
            c.status = NOT_REPARSED
            c.add_note(g.no_adapter)
        return
    cid = str(g.comp.get("id"))
    body = (g.adapter.name, cap.sha256, g.url)  # a page parse_many splits gives each part's record whatever the part it was named after
    key = (*body, g.comp.get("category"), g.comp.get("mpn"))
    parsed = cache.get(key)
    if parsed is None and body in cache and cache[body].record_of(cid) is not None:
        parsed = cache[body]
    feed = getattr(g.adapter, "feed_page_records", None)
    if parsed is None and feed is not None and g.adapter.is_feed_url(g.url):  # a structured feed page: every product's record (APC's store)
        try:
            recs = feed(CaptureStore.as_raw_capture(cap), Path(cap.path).read_bytes())
        except OSError as e:
            parsed = Reparsed({}, f"the saved capture is not readable: {describe(e)}")
        else:
            parsed = Reparsed({r.component_id(): r.to_component_dict() for r in recs}, None if recs else "the feed page gives no product", one_part=False)
        cache[key] = cache[body] = parsed  # one re-parse of the page serves every product on it
    if parsed is None:
        try:
            content = Path(cap.path).read_bytes()
        except OSError as e:
            parsed = Reparsed({}, f"the saved capture is not readable: {describe(e)}")
        else:
            # the frontier entry read at the capture's URL: the URL asked, which a redirected request's capture is filed under (SCR-049)
            parsed = reparse_capture(rt, g.adapter, index.record(g.adapter, cap.url, g.comp), cap, content)
        cache[key] = parsed
        if not parsed.one_part:
            cache[body] = parsed
    record = parsed.record_of(cid)
    for c in todo:
        if record is None:
            c.status, c.checked_on = NOT_REPARSED, checked_on
            c.add_note(parsed.why_not(cid))
        else:
            _compare(c, g.comp, record, checked_on)


def _check_online(rt: Runtime, g: _Group, todo: list[FieldCheck], found: Found, index: SourceIndex, cache: dict, st: Online) -> None:
    if g.adapter is None:
        for c in todo:
            c.status = NOT_REREAD
            c.add_note(f"{g.no_adapter}; a source is read again on its adapter's route only")
        return
    got = reread(rt, g.adapter, str(g.url), found.capture, st)
    today = rt.today.isoformat()
    if got.status in ("blocked", "gone", "failed"):
        status = {"blocked": BLOCKED, "gone": GONE, "failed": NOT_REREAD}[got.status]
        for c in todo:
            c.status, c.checked_on = status, today
            c.add_note(got.note)
        return
    stored = found.capture
    new = got.result.capture if got.result is not None else None
    if got.status == "unchanged":  # 304: the capture whose ETag made the GET conditional is today's body
        body, how, what = got.base, "304, the stored capture", None
    elif new is not None and stored is not None and new.sha256 == stored.sha256:
        body, how, what = new, "re-read, unchanged", f"unchanged since the capture of {_day(stored.fetched_at)} (same sha256)"
    elif new is not None:
        body, how = new, "re-read, changed" if stored is not None else "re-read"
        what = (f"changed since the capture of {_day(stored.fetched_at)} (sha256 {stored.sha256[:12]} to {new.sha256[:12]}); re-parsed" if stored is not None
                else f"no stored capture to compare with; today's body (sha256 {new.sha256[:12]}) re-parsed")
    else:
        body, how, what = None, None, "no body to re-parse"
    for c in todo:
        c.add_note(got.note)
        c.add_note(what)
        c.capture = {"sha256": body.sha256, "fetched_at": body.fetched_at, "how": how} if body is not None else None
    if body is None:
        for c in todo:
            c.status, c.checked_on = NOT_REREAD, today
        return
    _check_body(rt, g, todo, body, index, cache, today)


@dataclass
class Run:
    """One verification run: the verdict of every field it checked and, online, what reading the sources again met."""

    head: dict
    checks: list[FieldCheck]
    online: Online | None = None
    requests: int = 0
    plan: list[dict] = field(default_factory=list)


def run_checks(catalogue: str | Path | None = None, source: str | None = None, online: bool = False, settings: ScrapeSettings | None = None,
               rt: Runtime | None = None, dry_run: bool = False, max_json_pages: int = 40) -> Run:
    """Every field of a catalogue (a directory, default `CATALOG_DIR`, or a candidates file) checked against its source: offline the
    saved capture re-parsed, no request; `online` reads every source again on its own route. `source` keeps the fields whose source
    the named adapter re-parses; an input of a kept computed or calculator field that another source gives is reported as not
    checked in that run, never as verified. `dry_run` plans: what would be checked and on which route, nothing read. Assumes the
    catalogue's JSON as `load_records` reads it; raises OSError or ValueError when there is none."""
    if source is not None and source not in REGISTRY:
        raise KeyError(f"unknown source {source!r}; known: {', '.join(sorted(REGISTRY))}")
    rt = rt or runtime(settings)
    path = Path(catalogue) if catalogue else Path(rt.settings.catalogue_dir)
    records = load_records(path)
    index = SourceIndex(rt.settings.frontier_dir)
    groups = _groups(records, index)
    kept = [g for g in groups if g.kept(source)]
    head: dict = {"date": rt.today.isoformat(), "mode": "online" if online else "offline", "catalogue": str(path), "source": source,
                  "raw_dir": str(rt.settings.raw_dir), "records": len(records.components), "components": len({id(g.comp) for g in kept}),
                  "fields": sum(len(g.checks) for g in kept)}
    if dry_run:
        plan: dict[str, dict] = {}
        for g in kept:
            if g.url and g.url not in plan:
                route = "through its inputs" if g.calculator_only else route_of(g.adapter, g.url) if g.adapter else None
                plan[g.url] = {"url": g.url, "source": g.adapter.name if g.adapter else None, "route": route, **({"why": g.no_adapter} if g.no_adapter else {})}
        return Run(head, [], plan=list(plan.values()))
    finder = CaptureFinder(rt.store)
    finder.ledger = capture_ledger(rt.settings.candidates_dir, finder.served_urls)  # a redirected record's capture is the one that served its source
    st = Online(max_json_pages=max_json_pages) if online else None
    log_start = len(rt.fetcher.log)
    cache: dict = {}
    by_component: dict[int, list[FieldCheck]] = {}
    for g in groups:
        if g.kept(source):
            _check_group(rt, g, finder, index, cache, st)
        else:
            for c in g.checks:
                c.status = f"not checked in a run limited to {source}"
        by_component.setdefault(id(g.comp), []).extend(g.checks)
    for checks in by_component.values():
        _resolve_inputs(checks)
    reported = {id(c) for g in kept for c in g.checks}
    checks = [c for cs in by_component.values() for c in cs if id(c) in reported]
    return Run(head, checks, st, len(rt.fetcher.log) - log_start)


def _report_path(rt: Runtime, reports_dir: str | Path | None, catalogue: Path, source: str | None, online: bool) -> Path:
    """`provenance_<date>_<catalogue>_<digest>[_<source>][_online].json` in `reports_dir` (default `STATUS_DIR`): the catalogue's
    directory or file name (without `.json`) and the first eight hex digits of the SHA-1 of its resolved path, so two catalogues
    never write the same report, two directories of one name in different places included."""
    d = Path(reports_dir) if reports_dir else Path(rt.settings.status_dir)
    d.mkdir(parents=True, exist_ok=True)
    where = catalogue.resolve()
    tag = f"{where.name.removesuffix('.json')}_{hashlib.sha1(str(where).encode()).hexdigest()[:8]}"
    return d / f"provenance_{rt.today.isoformat()}_{tag}{'_' + source if source else ''}{'_online' if online else ''}.json"


def verify(catalogue: str | Path | None = None, source: str | None = None, online: bool = False, settings: ScrapeSettings | None = None, rt: Runtime | None = None,
           reports_dir: str | Path | None = None, dry_run: bool = False, max_json_pages: int = 40) -> dict:
    """`run_checks` and its report: the counts in all and per source, the captures compared, every field that did not verify with
    its reason, and online the requests made (the lines the run added to the fetcher's log: one per request, a retry and a request
    that failed otherwise included), the captures saved (bodies a later run can compare with; the evidence kept of a block or a
    shell is not one), the hosts a block stopped or that sat out the run, the sources gone and why no browser session could be
    started (`browser_unavailable`, None when none was needed or one started). Written
    to `provenance_<date>_<catalogue>_<digest>.json` (`_<source>` under a filter, `_online` online; `_report_path`) in
    `reports_dir`, default `STATUS_DIR` (catalog_data/reports); a dry run writes nothing and returns the plan. `max_json_pages`
    bounds a Shopify catalogue read as `jobs.discover` bounds it. Returns the report."""
    rt = rt or runtime(settings)
    run = run_checks(catalogue, source, online, rt=rt, dry_run=dry_run, max_json_pages=max_json_pages)
    if dry_run:
        return {**run.head, "dry_run": True, "would_check": run.plan}
    counts = Counter(c.status for c in run.checks)
    by_source: dict[str, Counter] = {}
    for c in run.checks:
        s = by_source.setdefault(c.source, Counter())
        s["fields"] += 1
        s[c.status] += 1
    report = {**run.head, "counts": dict(sorted(counts.items())), "by_source": {k: dict(sorted(v.items())) for k, v in sorted(by_source.items())},
              "captures": len({json.dumps(c.capture, sort_keys=True) for c in run.checks if c.capture})}
    if run.online is not None:
        report["requests"] = run.requests
        report["captures_saved"] = run.online.captures_saved
        report["blocked_hosts"] = dict(run.online.blocked)
        report["paused_hosts"] = {s.host: s.run_paused for s in rt.fetcher.pacer.hosts.values() if s.run_paused}
        report["gone"] = sorted(u for u, r in run.online.rereads.items() if r.status == "gone")
        report["browser_unavailable"] = run.online.no_browser
    report["not_verified"] = [c.as_dict() for c in run.checks if c.status != VERIFIED]
    out = _report_path(rt, reports_dir, Path(run.head["catalogue"]), source, online)
    report["report"] = str(out)
    out.write_text(json.dumps(report, indent=1, default=str))
    return report
