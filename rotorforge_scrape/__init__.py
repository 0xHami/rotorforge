"""rotorforge_scrape: the acquisition layer (docs/17_ACQUISITION.md). It runs on KRC machines and never inside the engine.

Milestone 3 fills this package with the undetected-chromedriver fetchers (SCR-003 onward). What exists now is
`rotorforge_scrape.gated`: the register of the sources Rotorforge cannot reach without the owner's hand, that is a
paid membership, an API key, a login or a written permission, with the exact steps to unlock each one and the
checklist items that wait on it (docs/18_GATED_SOURCES.md).
"""

__all__ = ["gated"]
