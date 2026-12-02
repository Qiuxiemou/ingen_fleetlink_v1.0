from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.models.protocol import CommandKind, Point


class CommandView(BaseModel):
    command_id: UUID
    robot_id: str
    operator_id: str
    idempotency_key: str
    command: CommandKind
    target: Point | None
    state: Literal[
        "QUEUED",
        "SENT",
        "ACKED",
        "EXECUTING",
        "SUCCEEDED",
        "FAILED",
        "EXPIRED",
        "CANCELLED",
    ]
    issued_at: datetime
    expires_at: datetime
    attempts: int
    reason: str | None
    robot_status: str | None


class LeaseView(BaseModel):
    robot_id: str
    lease_id: UUID | None
    holder: str | None
    acquired_at: datetime | None
    expires_at: datetime | None


class AuditEvent(BaseModel):
    audit_id: int
    robot_id: str
    command_id: UUID | None
    actor: str
    action: str
    at: datetime
    details: dict[str, object]
