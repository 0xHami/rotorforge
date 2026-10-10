"""Exchange rates (SCR-025): the ECB euro reference rates (daily XML, free, attribution) converted to USD cross rates. A listing
in another currency carries `fx_rate`, `fx_date` and `fx_source`; a rate older than the staleness limit is still used but
flagged, and a currency the table lacks leaves the listing unpriced in USD rather than guessed."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from xml.etree import ElementTree as ET

ECB_URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
ECB_NS = "{http://www.ecb.int/vocabulary/2002-08-01/eurofxref}"
STALE_AFTER_DAYS = 5  # the ECB publishes on TARGET business days; a weekend is not stale, a lost week is


@dataclass
class FxTable:
    date: date
    rates: dict[str, float]  # 1 EUR = rates[ccy] ccy
    source: str = "ecb"

    def to_usd(self, amount: float, currency: str) -> tuple[float | None, float | None]:
        """(amount in USD, rate used as USD per unit of `currency`); (None, None) when the currency is not in the table."""
        ccy = currency.upper()
        if ccy == "USD":
            return round(amount, 2), 1.0
        usd_per_eur = self.rates.get("USD")
        if usd_per_eur is None:
            return None, None
        if ccy == "EUR":
            return round(amount * usd_per_eur, 2), usd_per_eur
        per_eur = self.rates.get(ccy)
        if not per_eur:
            return None, None
        rate = usd_per_eur / per_eur
        return round(amount * rate, 2), rate

    def is_stale(self, today: date | None = None) -> bool:
        return (today or date.today()) - self.date > timedelta(days=STALE_AFTER_DAYS)

    def save(self, fx_dir: str | Path) -> Path:
        d = Path(fx_dir)
        d.mkdir(parents=True, exist_ok=True)
        p = d / f"{self.source}_{self.date.isoformat()}.json"
        p.write_text(json.dumps({"date": self.date.isoformat(), "source": self.source, "rates": self.rates}, indent=1))
        return p

    @classmethod
    def load_latest(cls, fx_dir: str | Path, source: str = "ecb") -> FxTable | None:
        d = Path(fx_dir)
        files = sorted(d.glob(f"{source}_*.json")) if d.exists() else []
        if not files:
            return None
        data = json.loads(files[-1].read_text())
        return cls(date.fromisoformat(data["date"]), {k: float(v) for k, v in data["rates"].items()}, data.get("source", source))


def parse_ecb(xml: bytes | str) -> FxTable:
    """The ECB daily file: one <Cube time=...> holding <Cube currency= rate=> children."""
    root = ET.fromstring(xml)
    day: date | None = None
    rates: dict[str, float] = {}
    for cube in root.iter(f"{ECB_NS}Cube"):
        if cube.get("time"):
            day = date.fromisoformat(cube.get("time"))
        if cube.get("currency") and cube.get("rate"):
            rates[cube.get("currency").upper()] = float(cube.get("rate"))
    if day is None or not rates:
        raise ValueError("not an ECB eurofxref file: no dated Cube with rates")
    rates["EUR"] = 1.0
    return FxTable(day, rates, "ecb")


@dataclass
class FxNote:
    rate: float | None
    fx_date: str | None
    source: str | None
    notes: list[str] = field(default_factory=list)


def convert(amount: float | None, currency: str, table: FxTable | None, today: date | None = None) -> tuple[float | None, FxNote]:
    if amount is None:
        return None, FxNote(None, None, None, ["no price on the listing"])
    if currency.upper() == "USD":
        return round(amount, 2), FxNote(1.0, None, None)
    if table is None:
        return None, FxNote(None, None, None, [f"no exchange-rate table; {currency} price left unconverted"])
    usd, rate = table.to_usd(amount, currency)
    if usd is None:
        return None, FxNote(None, table.date.isoformat(), table.source, [f"{currency} not in the {table.source} table of {table.date.isoformat()}"])
    notes = [f"{table.source} rate of {table.date.isoformat()} is older than {STALE_AFTER_DAYS} days"] if table.is_stale(today) else []
    return usd, FxNote(rate, table.date.isoformat(), table.source, notes)
