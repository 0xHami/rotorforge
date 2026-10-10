"""Repositories: every write to the tables goes through here (the index and thrust-table upkeep of DAT-013 lives in `ComponentRepo`).

Each repository wraps one `AsyncSession`, flushes after writes so ids are assigned, and never
commits: the caller owns the transaction.
"""
from .builds import BuildRepo
from .candidates import CandidateRepo, PromotionResult
from .captures import RawCaptureRepo
from .components import ComponentRepo, check_status
from .frontier import FrontierRepo
from .listings import FailureReportRepo, ListingRepo, UnmatchedListingRepo, unit_price
from .policies import DEFAULT_POLICY_NAME, PolicyRepo
from .presets import MarginPresetRepo
from .profiles import ProfileRepo
from .sources import SourceRepo
from .workshop import UserRepo, WorkshopItemRepo

__all__ = [
    "DEFAULT_POLICY_NAME",
    "BuildRepo",
    "CandidateRepo",
    "ComponentRepo",
    "FailureReportRepo",
    "FrontierRepo",
    "ListingRepo",
    "MarginPresetRepo",
    "PolicyRepo",
    "ProfileRepo",
    "PromotionResult",
    "RawCaptureRepo",
    "SourceRepo",
    "UnmatchedListingRepo",
    "UserRepo",
    "WorkshopItemRepo",
    "check_status",
    "unit_price",
]
