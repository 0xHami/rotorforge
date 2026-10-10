"""Shared repository base."""
from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from typing import TypeVar

from sqlalchemy.ext.asyncio import AsyncSession

T = TypeVar("T")

# Keep IN (...) lists under every dialect's bound-parameter limit.
CHUNK = 500


def chunks(items: Iterable[T], size: int = CHUNK) -> Iterator[Sequence[T]]:
    """Yield `items` in lists of at most `size`."""
    buf: list[T] = []
    for it in items:
        buf.append(it)
        if len(buf) >= size:
            yield buf
            buf = []
    if buf:
        yield buf


class Repo:
    """A repository holds one `AsyncSession`. Repositories flush so ids are assigned, but never commit: the caller owns the transaction."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
