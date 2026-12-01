"""Switchable faults — every mock can be made to fail on demand.

A demo that only ever shows the happy path teaches the audience nothing about
what happens when ProGres is down on distribution day. Each mock therefore
exposes a control endpoint:

    POST /__mock__/fault {"mode": "ok|error|timeout|slow", "seconds": 5}
    GET  /__mock__/fault            current state
    POST /__mock__/reset            back to ok

Modes
    ok        normal canned response
    error     HTTP 503 with an upstream-style error body
    timeout   never responds (sleeps far beyond any sane client timeout)
    slow      responds after `seconds`, to exercise client timeouts
"""

import asyncio
from dataclasses import dataclass

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel


@dataclass
class FaultState:
    mode: str = "ok"
    seconds: float = 5.0


class FaultRequest(BaseModel):
    mode: str = "ok"
    seconds: float = 5.0


def make_fault_router(state: FaultState, system: str) -> APIRouter:
    router = APIRouter(prefix="/__mock__", tags=["mock-control"])

    @router.get("/fault")
    async def get_fault():
        return {"system": system, "mode": state.mode, "seconds": state.seconds}

    @router.post("/fault")
    async def set_fault(req: FaultRequest):
        if req.mode not in ("ok", "error", "timeout", "slow"):
            raise HTTPException(400, f"unknown mode {req.mode!r}")
        state.mode = req.mode
        state.seconds = req.seconds
        return {"system": system, "mode": state.mode, "seconds": state.seconds}

    @router.post("/reset")
    async def reset():
        state.mode, state.seconds = "ok", 5.0
        return {"system": system, "mode": state.mode}

    return router


async def apply_fault(state: FaultState, system: str) -> None:
    """Call at the top of every mock endpoint."""
    if state.mode == "error":
        raise HTTPException(503, f"MOCK {system}: simulated upstream failure")
    if state.mode == "timeout":
        await asyncio.sleep(3600)
    if state.mode == "slow":
        await asyncio.sleep(state.seconds)
