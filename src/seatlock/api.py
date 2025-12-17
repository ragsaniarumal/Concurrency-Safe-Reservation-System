from __future__ import annotations

import os

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .db import Database
from .service import ReservationService


class SlotCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    capacity: int = Field(ge=0)


class HoldCreate(BaseModel):
    slot_id: int
    user_id: str = Field(min_length=1, max_length=120)
    idempotency_key: str | None = Field(default=None, max_length=200)
    ttl_seconds: float | None = Field(default=None, gt=0)


def create_app(database_path: str | None = None):
    path = database_path or os.environ.get(
        "SEATLOCK_DB",
        "data/seatlock.db",
    )
    service = ReservationService(Database(path))

    app = FastAPI(
        title="SeatLock",
        version="1.0.0",
        description="Concurrency-safe scarce-capacity reservation holds.",
    )

    @app.post("/slots")
    def create_slot(body: SlotCreate):
        slot_id = service.create_slot(
            body.name,
            body.capacity,
        )
        return service.get_slot(slot_id)

    @app.get("/slots/{slot_id}")
    def get_slot(slot_id: int):
        slot = service.get_slot(slot_id)
        if slot is None:
            raise HTTPException(status_code=404, detail="slot not found")
        return {
            **slot,
            "invariant": service.inventory_invariant(slot_id),
        }

    @app.post("/holds")
    def create_hold(body: HoldCreate):
        result = service.create_hold(
            body.slot_id,
            body.user_id,
            idempotency_key=body.idempotency_key,
            ttl_seconds=body.ttl_seconds,
        )
        if not result.ok:
            status = 409 if result.reason == "sold_out" else 404
            raise HTTPException(status_code=status, detail=result.reason)
        return {
            "hold_id": result.hold_id,
            "duplicate": result.duplicate,
            "reason": result.reason,
        }

    @app.get("/holds/{hold_id}")
    def get_hold(hold_id: str):
        hold = service.get_hold(hold_id)
        if hold is None:
            raise HTTPException(status_code=404, detail="hold not found")
        return hold

    @app.post("/holds/{hold_id}/confirm")
    def confirm_hold(hold_id: str):
        result = service.confirm_hold(hold_id)
        if not result.ok:
            raise HTTPException(status_code=409, detail=result.reason)
        return {
            "reservation_id": result.reservation_id,
            "reason": result.reason,
        }

    @app.post("/holds/{hold_id}/cancel")
    def cancel_hold(hold_id: str):
        if not service.cancel_hold(hold_id):
            raise HTTPException(
                status_code=409,
                detail="hold cannot be cancelled",
            )
        return {"hold_id": hold_id, "status": "cancelled"}

    @app.post("/maintenance/expire-holds")
    def expire_holds():
        return {"expired": service.expire_holds()}

    return app


app = create_app()
