"""APC PER3_*.dat performance files -> propeller coefficients.

APC publishes computed performance for every propeller as plain-text files
(apcprop.com/technical-information/performance-data). Each file opens with a header line that names the propeller with its
decimal points and the file it was written to ('10.5x4.5    (105x45.dat)'), then holds blocks, one per RPM, with columns
V (mph), J, Pe, Ct, Cp, PWR (Hp), Torque (In-Lbf), Thrust (Lbf) and more. The static (J = 0) row of each block gives ct0 / cp0;
the median across RPM blocks is used, and the spread is reported. The format is parsed defensively because APC has changed
column sets between software versions; validate against a real file.

The size is the header's: the file name drops the decimal points ('PER3_105x45.dat' is the 10.5x4.5), so the name is read only to
check the header against it (`read_per3`). A PER3 file states no blade count; one is read only from a header line that states it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from statistics import median
from urllib.parse import unquote, urlsplit


def parse_per3(text: str) -> dict:
    blocks: list[dict] = []
    rpm = None
    header: list[str] | None = None
    for line in text.splitlines():
        m = re.search(r"PROP RPM\s*=\s*(\d+)", line)
        if m:
            rpm = int(m.group(1))
            header = None
            continue
        if rpm is None:
            continue
        if re.search(r"\bJ\b", line) and re.search(r"\bCt\b", line) and re.search(r"\bCp\b", line):
            header = re.split(r"\s{2,}|\t", line.strip())
            header = [h.strip() for h in header if h.strip()]
            continue
        if header and re.match(r"^\s*-?\d", line):
            vals = re.split(r"\s+", line.strip())
            if len(vals) < len(header):
                continue
            row = {h: _f(v) for h, v in zip(header, vals)}
            if row.get("J") is not None and abs(row["J"]) < 1e-9:
                blocks.append({"rpm": rpm, "ct0": row.get("Ct"), "cp0": row.get("Cp"), "thrust_lbf": row.get("Thrust"), "pwr_hp": row.get("PWR")})
    cts = [b["ct0"] for b in blocks if b.get("ct0")]
    cps = [b["cp0"] for b in blocks if b.get("cp0")]
    return {
        "ct0": median(cts) if cts else None,
        "cp0": median(cps) if cps else None,
        "ct_spread": (max(cts) - min(cts)) / median(cts) if cts else None,
        "cp_spread": (max(cps) - min(cps)) / median(cps) if cps else None,
        "blocks": len(blocks),
        "rpm_range": (min(b["rpm"] for b in blocks), max(b["rpm"] for b in blocks)) if blocks else None,
    }


def _f(s: str) -> float | None:
    try:
        return float(s)
    except ValueError:
        return None


# the header's first line: the propeller as APC names it, then the file it was written to in brackets ('10x5.8EP(F2B)   (10x58EP(F2B).dat)')
_HEADER = re.compile(r"^\s*(?P<label>\S(?:.*?\S)?)\s+\((?P<file>[^\s].*\.dat)\)\s*$", re.I)
# a size as printed: each figure whole (CLAUDE.md section 2: no digit caps), the decimal point where the printing has one
_SIZE = re.compile(r"^(?P<d>\d+(?:\.\d+)?)x(?P<p>\d+(?:\.\d+)?)(?!\d)(?!\.\d)", re.I)
# the size a file name prints: 'PER3_105x45.dat', '1225x375.dat'
_NAME_SIZE = re.compile(r"^(?:PER3_)?(?P<d>\d+(?:\.\d+)?)x(?P<p>\d+(?:\.\d+)?)(?!\d)(?!\.\d)", re.I)
# a blade count a header line states: '3 blades', '4-blade', 'Blades: 3'
_BLADES = re.compile(r"(?<![\d.])(?P<n>\d+)\s*-?\s*blades?\b|\bblades?\s*[:=]\s*(?P<m>\d+)(?![\d.])", re.I)


@dataclass
class Per3Header:
    """A PER3 file's first header line: the propeller as printed ('10.5x4.5'), its diameter and pitch as printed, and the file name
    in brackets ('105x45.dat'); `quoted` cites both as printed ("'10.5x4.5' (105x45.dat)")."""

    label: str
    file: str
    d: str
    p: str

    @property
    def quoted(self) -> str:
        return f"'{self.label}' ({self.file})"


def per3_header(text: str) -> Per3Header | None:
    """The first non-blank line of a PER3 file when it reads '<label>  (<file>.dat)' and its label starts with a size ('10.5x4.5',
    '10x4.5MR', '12.25x3.75'); None otherwise."""
    first = next((line.strip() for line in text.splitlines() if line.strip()), None)
    if first is None:
        return None
    m = _HEADER.match(first)
    if not m:
        return None
    size = _SIZE.match(m.group("label"))
    if not size:
        return None
    return Per3Header(label=m.group("label"), file=m.group("file"), d=size.group("d"), p=size.group("p"))


def file_name(url: str) -> str:
    """The file a URL names: its path's last segment, percent-decoded ('https://www.apcprop.com/files/PER3_105x45.dat' gives
    'PER3_105x45.dat'); never the query or the fragment."""
    return unquote(urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1])


def name_size(name: str) -> tuple[str, str] | None:
    """The size a PER3 file name prints, as printed: 'PER3_105x45.dat' gives ('105', '45'), 'PER3_10x45MR.dat' ('10', '45'); None for a
    name that prints none. APC's file names drop the decimal points, so these are digits to check a header against, never a size."""
    m = _NAME_SIZE.match(name)
    return (m.group("d"), m.group("p")) if m else None


def header_blades(text: str) -> tuple[int, str] | None:
    """A blade count a line of the file's header states (the lines before the first RPM block: '3 blades', 'Blades: 3'), with the line;
    None when no header line states one, or when two lines state different counts. APC's PER3 files state none (read 2026-11-07)."""
    found: dict[int, str] = {}
    for line in text.splitlines():
        if re.search(r"PROP RPM\s*=", line):
            break
        for m in _BLADES.finditer(line):
            found.setdefault(int(m.group("n") or m.group("m")), line.strip())
    if len(found) != 1:
        return None
    n, line = next(iter(found.items()))
    return n, line


@dataclass
class Per3Reading:
    """What `read_per3` makes of one PER3 file: the typed fields, each field's provenance note, the record's notes, and `held`, the
    reason the record cannot be filed (None when it can)."""

    fields: dict = field(default_factory=dict)
    field_note: dict[str, str] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    held: str | None = None


NO_BLADES = ("blades: the PER3 file states no blade count, and no saved APC page states one for this propeller; the record waits for a "
             "publisher's statement (promote holds a propeller whose blade count no publisher states: the schema's two carry no source)")


def read_per3(text: str, url: str) -> Per3Reading:
    """One PER3 file published at `url`: the diameter and pitch as its header prints them, ct0 and cp0 from its static rows
    (`parse_per3`), and the blade count only where a header line states it (`header_blades`). Assumes `text` is the file as saved.

    The header is checked against the name the URL gives the file: the file in the header's brackets must be the URL's file without
    APC's 'PER3_' prefix, and the header's size with its decimal points dropped must be the size the name prints ('10.5x4.5' and
    'PER3_105x45.dat' agree; equal strings, no tolerance). A file without such a header, a name that prints no size, or a header and a
    name that disagree is held with both statements: which propeller the file describes is then not told."""
    out = Per3Reading()
    name = file_name(url)
    head = per3_header(text)
    if head is None:
        out.held = f"the file at {url} prints no PER3 header line ('<size>  (<file>.dat)'): the propeller it describes is not told"
        return out
    named = name_size(name)
    if named is None:
        out.held = f"the URL's file name '{name}' prints no size to check the header {head.quoted} against"
        return out
    own = re.sub(r"(?i)^PER3_", "", name)
    if head.file != own:
        out.held = (f"the header {head.quoted} names the file {head.file} and the URL names {name}: which propeller the file describes "
                    "is not told")
        return out
    if (head.d.replace(".", ""), head.p.replace(".", "")) != named:
        out.held = (f"the header {head.quoted} prints {head.d}x{head.p} and the file name '{name}' prints {named[0]}x{named[1]}, which "
                    "disagree: which propeller the file describes is not told")
        return out
    printed = f"as printed in the PER3 header {head.quoted}"
    out.fields["diameter_in"], out.fields["pitch_in"] = float(head.d), float(head.p)
    for f in ("diameter_in", "pitch_in"):
        out.field_note[f] = f"diameter_in {head.d}, pitch_in {head.p} {printed}"
    blades = header_blades(text)
    if blades is not None:
        out.fields["blades"] = blades[0]
        out.field_note["blades"] = f"blades {blades[0]} as printed in the PER3 header line '{blades[1]}'"
    else:
        out.notes.append(NO_BLADES)
    d = parse_per3(text)
    if d["ct0"] and d["cp0"]:
        out.fields["ct0"], out.fields["cp0"] = d["ct0"], d["cp0"]
        out.notes.append(f"APC static coefficients from {d['blocks']} RPM blocks, spread ct {d['ct_spread']:.2f} cp {d['cp_spread']:.2f}")
    return out
