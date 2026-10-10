"""/ws/live — the Mode 2 session (API-012).

The client sends {"type": "fields", "seq": n, "fields": {...partial RequirementSet...}} on every change.
The server answers {"type": "feasibility", "seq": n, "data": Feasibility} at once, then
{"type": "result", "seq": n, "data": Build | Refusal} when no field is missing. One engine run
per message, in a worker thread; a newer message cancels the pending one and stale answers
are dropped, so the last message always wins. Invalid fields come back as {"type": "invalid",
"seq": n, "errors": [...]}. Refusals are results with ok=false, never a separate type.
"""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError
from starlette.websockets import WebSocketState

from rotorforge_db.repo import BuildRepo
from rotorforge_engine.schema import RequirementSet

from ..util import json_safe

router = APIRouter()


@router.websocket("/ws/live")
async def live(ws: WebSocket) -> None:
    st = ws.app.state
    key = st.settings.api_key
    if key and ws.headers.get("X-API-Key") != key and ws.query_params.get("api_key") != key:
        await ws.close(code=4401)
        return
    await ws.accept()
    latest = {"seq": -1}
    pending: asyncio.Task | None = None

    async def send(seq: int, msg: dict) -> None:
        if seq != latest["seq"] or ws.client_state != WebSocketState.CONNECTED:
            return  # stale or gone
        await ws.send_json(json_safe(msg))

    async def run(seq: int, req: RequirementSet) -> None:
        eng = st.engine
        env = await asyncio.to_thread(eng.feasibility, req)
        await send(seq, {"type": "feasibility", "seq": seq, "data": env.model_dump(mode="json")})
        if req.missing_fields():
            return
        result = await asyncio.to_thread(eng.build, req)
        if result.run is not None:
            async with st.sessions() as session:
                await BuildRepo(session).save(result.run.run_id, req.model_dump(mode="json"), result.model_dump(mode="json"),
                                              policy_id=st.policy_row_id, catalogue_hash=result.run.catalogue_hash, owner=None)
                await session.commit()
        await send(seq, {"type": "result", "seq": seq, "data": result.model_dump(mode="json")})

    try:
        while True:
            msg = await ws.receive_json()
            seq = int(msg.get("seq", latest["seq"] + 1))
            latest["seq"] = seq
            if msg.get("type") != "fields":
                await ws.send_json({"type": "invalid", "seq": seq, "errors": ["expected type 'fields'"]})
                continue
            try:
                req = RequirementSet.model_validate(msg.get("fields") or {})
            except ValidationError as e:
                await ws.send_json({"type": "invalid", "seq": seq, "errors": json_safe(e.errors())})
                continue
            if pending is not None and not pending.done():
                pending.cancel()
            pending = asyncio.create_task(run(seq, req))
    except WebSocketDisconnect:
        pass
    finally:
        if pending is not None and not pending.done():
            pending.cancel()
