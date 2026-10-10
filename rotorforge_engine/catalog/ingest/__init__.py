"""Source ingestion: fetch, parse (HTML / PDF / APC .dat / image / calculator UI), record provenance, validate, promote."""
from .base import CandidateRecord, RawCapture, make_source, save_capture, write_candidates  # noqa: F401
from .normalise import canonical_key, normalise_record, prop_size  # noqa: F401
