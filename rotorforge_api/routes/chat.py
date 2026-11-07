"""Mode 3 over HTTP (LLM-010): one intake session per session id, the model behind the provider switch, every run persisted.

POST /api/chat {session_id?, message} -> the assistant's reply, the field state, what is missing, the latest feasibility
envelope, the result when a build ran (also stored like any other run, so the result page exists), the tools called, the
warnings (stripped numbers, refused margin changes) and the token usage so far. Sessions live in memory for a few hours.
With no provider configured the route answers 503 and says how to turn Mode 3 on.
"""
from __future__ import annotations

import asyncio
import secrets
import time
from dataclasses import dataclass, field

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from rotorforge_db.repo import ProfileRepo
from rotorforge_llm import IntakeSession

from ..deps import get_session
from ..util import respond
from .build import persist

router = APIRouter(prefix="/api/chat", tags=["chat"])
MAX_SESSIONS = 500
SESSION_TTL_S = 4 * 3600.0


class ChatIn(BaseModel):
    session_id: str | None = None
    message: str = Field(..., min_length=1, max_length=4000)


@dataclass
class ChatEntry:
    session: IntakeSession
    profiles: list[dict] = field(default_factory=list)
    touched: float = field(default_factory=time.monotonic)


def _client(request: Request):
    client = getattr(request.app.state, "llm_client", None)
    if client is None:
        raise HTTPException(503, "Mode 3 is off on this server: set LLM_ENABLED=true with ANTHROPIC_API_KEY for the model, or LLM_PROVIDER=fake for the "
                                 "rule-based stand-in that drives the same tools without a key (docs/SERVICE.md)")
    return client


def _store(request: Request) -> dict[str, ChatEntry]:
    return request.app.state.chat_sessions


def _evict(store: dict[str, ChatEntry]) -> None:
    now = time.monotonic()
    for sid in [k for k, e in store.items() if now - e.touched > SESSION_TTL_S]:
        del store[sid]
    while len(store) > MAX_SESSIONS:
        del store[next(iter(store))]


def _payload(sid: str, entry: ChatEntry, turn=None, provider: str | None = None) -> dict:
    sess = entry.session
    last = turn or (sess.turns[-1] if sess.turns else None)
    return {"session_id": sid, "provider": provider, "reply": last.reply if last else None, "fields": dict(sess.fields),
            "missing_fields": sess.executor.missing_fields(), "feasibility": last.feasibility if last else sess.executor.last_feasibility,
            "result": last.result if last else None, "tool_calls": last.tool_calls if last else [], "warnings": last.warnings if last else [],
            "usage": sess.usage.as_dict(sess.settings), "transcript": sess.transcript(), "turns": len(sess.turns)}


@router.post("")
async def chat(body: ChatIn, request: Request, session: AsyncSession = Depends(get_session)) -> JSONResponse:
    client = _client(request)
    store = _store(request)
    _evict(store)
    rows = await ProfileRepo(session).list(owner=request.headers.get("X-User"))
    profiles = [{"name": r.name, "requirement": r.requirement} for r in rows]
    sid = body.session_id or secrets.token_hex(8)
    entry = store.get(sid)
    if entry is None:
        entry = ChatEntry(session=None, profiles=profiles)  # type: ignore[arg-type]
        entry.session = IntakeSession(client, request.app.state.engine, profiles=lambda e=entry: e.profiles, settings=request.app.state.llm_settings)
        store[sid] = entry
    entry.profiles = profiles
    entry.touched = time.monotonic()
    turn = await asyncio.to_thread(entry.session.handle, body.message)
    ex = entry.session.executor
    if turn.result is not None and ex.last_result is not None and ex.last_requirement is not None:
        await persist(request, session, ex.last_requirement, ex.last_result)
    return respond(_payload(sid, entry, turn, client.model))


@router.get("/{session_id}")
async def get_chat(session_id: str, request: Request) -> JSONResponse:
    entry = _store(request).get(session_id)
    if entry is None:
        raise HTTPException(404, f"no chat session {session_id}")
    client = getattr(request.app.state, "llm_client", None)
    return respond(_payload(session_id, entry, None, client.model if client else None))


@router.delete("/{session_id}", status_code=204)
async def delete_chat(session_id: str, request: Request) -> Response:
    if _store(request).pop(session_id, None) is None:
        raise HTTPException(404, f"no chat session {session_id}")
    return Response(status_code=204)
