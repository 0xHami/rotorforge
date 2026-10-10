"""Repositories: every write to the tables goes through here (the index and thrust-table upkeep of DAT-013 lives in `ComponentRepo`).

Each repository wraps one `AsyncSession`, flushes after writes so ids are assigned, and never
commits: the caller owns the transaction.
"""
from .builds import BuildRepo  # noqa: F401
from .candidates import CandidateRepo, PromotionResult  # noqa: F401
from .captures import RawCaptureRepo  # noqa: F401
from .components import ComponentRepo, check_status  # noqa: F401
from .frontier import FrontierRepo  # noqa: F401
from .listings import FailureReportRepo, ListingRepo, UnmatchedListingRepo, unit_price  # noqa: F401
from .policies import DEFAULT_POLICY_NAME, PolicyRepo  # noqa: F401
from .presets import MarginPresetRepo  # noqa: F401
from .profiles import ProfileRepo  # noqa: F401
from .sources import SourceRepo  # noqa: F401
from .workshop import UserRepo, WorkshopItemRepo  # noqa: F401

__all__ = [
    "BuildRepo", "CandidateRepo", "ComponentRepo", "DEFAULT_POLICY_NAME", "FailureReportRepo", "FrontierRepo",
    "ListingRepo", "MarginPresetRepo", "PolicyRepo", "ProfileRepo", "PromotionResult", "RawCaptureRepo",
    "SourceRepo", "UnmatchedListingRepo", "UserRepo", "WorkshopItemRepo", "check_status", "unit_price",
]
