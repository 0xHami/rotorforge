"""rotorforge_scrape: the acquisition layer (docs/ACQUISITION.md). It runs on KRC machines and never inside the engine.

Layout (docs/ACQUISITION.md): `settings` (paths, pacing, window), `access` (the register as the fetch run sees it), `robots`,
`pacing`, `http` (requests + conditional GET, the only plain-HTTP path), `browser` (undetected-chromedriver behind an
interface, with block detection), `capture` (verbatim bodies under catalog_data/raw/<host>/), `frontier` (what is due),
`discovery` (sitemaps, platform JSON, pagination), `platforms` (Shopify / WooCommerce / JSON-LD), `adapters/` (one object
per publisher), `listings/` (extract, variants, match, fx, shipping, writer), `jobs`, `status`, `cli`, and `gated` (the
sources that wait on the owner's hand, docs/SOURCES.md).
"""

__all__ = ["gated"]
