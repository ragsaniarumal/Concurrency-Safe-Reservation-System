from __future__ import annotations

from dataclasses import dataclass


@dataclass
class HoldResult:
    ok: bool
    hold_id: str | None
    reason: str | None
    duplicate: bool = False


@dataclass
class ConfirmResult:
    ok: bool
    reservation_id: str | None
    reason: str | None
