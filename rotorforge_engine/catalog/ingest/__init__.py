"""Source ingestion: fetch, parse (HTML / PDF / APC .dat / image / calculator UI), record provenance, validate, promote."""
from .base import (  # noqa: F401
    CandidateRecord,
    RawCapture,
    make_source,
    save_capture,
    write_candidates,
)
from .normalise import canonical_key, normalise_record, prop_size  # noqa: F401
