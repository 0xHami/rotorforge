"""Dependencies: the app state (catalogue, policy, engine, database) and a session per request."""
from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import Request, WebSocket
from sqlalchemy.ext.asyncio import AsyncSession

from rotorforge_engine import Catalogue, Engine, Policy


def state(request: Request | WebSocket):
    return request.app.state


def get_engine(request: Request) -> Engine:
    return request.app.state.engine


def get_catalogue(request: Request) -> Catalogue:
    return request.app.state.cat


def get_policy(request: Request) -> Policy:
    return request.app.state.policy


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.sessions() as session:
        yield session
