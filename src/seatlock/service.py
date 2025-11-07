from __future__ import annotations

import sqlite3
import time
import uuid

from .db import Database
from .models import ConfirmResult, HoldResult


class ReservationService:
    def __init__(
        self,
        db: Database,
        *,
        hold_ttl_seconds: float = 300.0,
        busy_retry_attempts: int = 8,
        busy_retry_base_seconds: float = 0.002,
        clock=time.time,
    ):
        self.db = db
        self.hold_ttl_seconds = float(hold_ttl_seconds)
        self.busy_retry_attempts = int(busy_retry_attempts)
        self.busy_retry_base_seconds = float(busy_retry_base_seconds)
        self.clock = clock

    def create_slot(self, name: str, capacity: int):
        capacity = int(capacity)
        if capacity < 0:
            raise ValueError("capacity must be non-negative")
        now = float(self.clock())
        with self.db.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO slots(name, capacity, available, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (name, capacity, capacity, now),
            )
            return int(cur.lastrowid)

    def get_slot(self, slot_id: int):
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM slots WHERE id = ?",
                (int(slot_id),),
            ).fetchone()
        return dict(row) if row else None

    def _begin_immediate_with_retry(self, conn):
        last = None
        for attempt in range(self.busy_retry_attempts):
            try:
                conn.execute("BEGIN IMMEDIATE")
                return
            except sqlite3.OperationalError as exc:
                last = exc
                if "locked" not in str(exc).lower():
                    raise
                time.sleep(
                    self.busy_retry_base_seconds * (2 ** attempt)
                )
        raise last or RuntimeError("could not acquire write transaction")

    def create_hold(
        self,
        slot_id: int,
        user_id: str,
        *,
        idempotency_key: str | None = None,
        hold_id: str | None = None,
        ttl_seconds: float | None = None,
    ):
        now = float(self.clock())
        expires_at = now + (
            self.hold_ttl_seconds
            if ttl_seconds is None
            else float(ttl_seconds)
        )
        hold_id = hold_id or str(uuid.uuid4())

        with self.db.connect() as conn:
            self._begin_immediate_with_retry(conn)
            try:
                if idempotency_key:
                    existing = conn.execute(
                        """
                        SELECT id, status
                        FROM holds
                        WHERE idempotency_key = ?
                        """,
                        (idempotency_key,),
                    ).fetchone()
                    if existing is not None:
                        conn.execute("COMMIT")
                        return HoldResult(
                            ok=True,
                            hold_id=str(existing["id"]),
                            reason=str(existing["status"]),
                            duplicate=True,
                        )

                updated = conn.execute(
                    """
                    UPDATE slots
                    SET available = available - 1
                    WHERE id = ? AND available > 0
                    """,
                    (int(slot_id),),
                )

                if updated.rowcount != 1:
                    slot_exists = conn.execute(
                        "SELECT 1 FROM slots WHERE id = ?",
                        (int(slot_id),),
                    ).fetchone()
                    conn.execute("ROLLBACK")
                    return HoldResult(
                        ok=False,
                        hold_id=None,
                        reason=(
                            "sold_out"
                            if slot_exists
                            else "slot_not_found"
                        ),
                    )

                conn.execute(
                    """
                    INSERT INTO holds(
                        id, slot_id, user_id, status,
                        expires_at, idempotency_key,
                        created_at, updated_at
                    )
                    VALUES (?, ?, ?, 'active', ?, ?, ?, ?)
                    """,
                    (
                        hold_id,
                        int(slot_id),
                        user_id,
                        expires_at,
                        idempotency_key,
                        now,
                        now,
                    ),
                )

                conn.execute("COMMIT")
                return HoldResult(
                    ok=True,
                    hold_id=hold_id,
                    reason=None,
                    duplicate=False,
                )
            except Exception:
                try:
                    conn.execute("ROLLBACK")
                except Exception:
                    pass
                raise

    def get_hold(self, hold_id: str):
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM holds WHERE id = ?",
                (hold_id,),
            ).fetchone()
        return dict(row) if row else None

    def confirm_hold(self, hold_id: str):
        now = float(self.clock())
        reservation_id = str(uuid.uuid4())

        with self.db.connect() as conn:
            self._begin_immediate_with_retry(conn)
            try:
                hold = conn.execute(
                    "SELECT * FROM holds WHERE id = ?",
                    (hold_id,),
                ).fetchone()

                if hold is None:
                    conn.execute("ROLLBACK")
                    return ConfirmResult(False, None, "hold_not_found")

                if hold["status"] == "confirmed":
                    existing = conn.execute(
                        """
                        SELECT id FROM reservations
                        WHERE hold_id = ?
                        """,
                        (hold_id,),
                    ).fetchone()
                    conn.execute("COMMIT")
                    return ConfirmResult(
                        True,
                        str(existing["id"]) if existing else None,
                        "already_confirmed",
                    )

                if hold["status"] != "active":
                    conn.execute("ROLLBACK")
                    return ConfirmResult(
                        False,
                        None,
                        f"hold_{hold['status']}",
                    )

                if float(hold["expires_at"]) <= now:
                    conn.execute(
                        """
                        UPDATE holds
                        SET status = 'expired', updated_at = ?
                        WHERE id = ? AND status = 'active'
                        """,
                        (now, hold_id),
                    )
                    conn.execute(
                        """
                        UPDATE slots
                        SET available = available + 1
                        WHERE id = ?
                        """,
                        (int(hold["slot_id"]),),
                    )
                    conn.execute("COMMIT")
                    return ConfirmResult(False, None, "hold_expired")

                conn.execute(
                    """
                    UPDATE holds
                    SET status = 'confirmed', updated_at = ?
                    WHERE id = ?
                    """,
                    (now, hold_id),
                )
                conn.execute(
                    """
                    INSERT INTO reservations(
                        id, hold_id, slot_id, user_id,
                        status, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, 'confirmed', ?, ?)
                    """,
                    (
                        reservation_id,
                        hold_id,
                        int(hold["slot_id"]),
                        str(hold["user_id"]),
                        now,
                        now,
                    ),
                )
                conn.execute("COMMIT")

                return ConfirmResult(
                    True,
                    reservation_id,
                    None,
                )
            except Exception:
                try:
                    conn.execute("ROLLBACK")
                except Exception:
                    pass
                raise

    def expire_holds(self, now: float | None = None):
        now = float(self.clock() if now is None else now)

        with self.db.connect() as conn:
            self._begin_immediate_with_retry(conn)
            try:
                expired = conn.execute(
                    """
                    SELECT id, slot_id
                    FROM holds
                    WHERE status = 'active'
                      AND expires_at <= ?
                    """,
                    (now,),
                ).fetchall()

                for row in expired:
                    conn.execute(
                        """
                        UPDATE holds
                        SET status = 'expired', updated_at = ?
                        WHERE id = ? AND status = 'active'
                        """,
                        (now, row["id"]),
                    )
                    conn.execute(
                        """
                        UPDATE slots
                        SET available = available + 1
                        WHERE id = ?
                        """,
                        (int(row["slot_id"]),),
                    )

                conn.execute("COMMIT")
                return len(expired)
            except Exception:
                try:
                    conn.execute("ROLLBACK")
                except Exception:
                    pass
                raise

    def cancel_hold(self, hold_id: str):
        now = float(self.clock())

        with self.db.connect() as conn:
            self._begin_immediate_with_retry(conn)
            try:
                hold = conn.execute(
                    "SELECT * FROM holds WHERE id = ?",
                    (hold_id,),
                ).fetchone()
                if hold is None:
                    conn.execute("ROLLBACK")
                    return False

                if hold["status"] == "active":
                    conn.execute(
                        """
                        UPDATE holds
                        SET status='cancelled', updated_at=?
                        WHERE id=?
                        """,
                        (now, hold_id),
                    )
                    conn.execute(
                        """
                        UPDATE slots
                        SET available = available + 1
                        WHERE id=?
                        """,
                        (int(hold["slot_id"]),),
                    )
                    conn.execute("COMMIT")
                    return True

                if hold["status"] == "confirmed":
                    reservation = conn.execute(
                        """
                        SELECT id, status
                        FROM reservations
                        WHERE hold_id=?
                        """,
                        (hold_id,),
                    ).fetchone()
                    if reservation and reservation["status"] == "confirmed":
                        conn.execute(
                            """
                            UPDATE reservations
                            SET status='cancelled', updated_at=?
                            WHERE id=?
                            """,
                            (now, reservation["id"]),
                        )
                        conn.execute(
                            """
                            UPDATE holds
                            SET status='cancelled', updated_at=?
                            WHERE id=?
                            """,
                            (now, hold_id),
                        )
                        conn.execute(
                            """
                            UPDATE slots
                            SET available = available + 1
                            WHERE id=?
                            """,
                            (int(hold["slot_id"]),),
                        )
                        conn.execute("COMMIT")
                        return True

                conn.execute("ROLLBACK")
                return False
            except Exception:
                try:
                    conn.execute("ROLLBACK")
                except Exception:
                    pass
                raise

    def list_holds(self, slot_id: int | None = None):
        sql = "SELECT * FROM holds"
        params = []
        if slot_id is not None:
            sql += " WHERE slot_id = ?"
            params.append(int(slot_id))
        sql += " ORDER BY created_at, id"

        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    def inventory_invariant(self, slot_id: int):
        slot = self.get_slot(slot_id)
        if slot is None:
            return None

        with self.db.connect() as conn:
            occupied = conn.execute(
                """
                SELECT COUNT(*) AS n
                FROM holds
                WHERE slot_id=?
                  AND status IN ('active','confirmed')
                """,
                (int(slot_id),),
            ).fetchone()["n"]

        return {
            "capacity": int(slot["capacity"]),
            "available": int(slot["available"]),
            "occupied": int(occupied),
            "valid": (
                int(slot["available"]) >= 0
                and int(slot["available"]) + int(occupied)
                == int(slot["capacity"])
            ),
        }
