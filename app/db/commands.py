from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class LeaseRow(Base):
    __tablename__ = "fleetlink_leases"
    robot_id: Mapped[str] = mapped_column(
        ForeignKey("robots.robot_id"), primary_key=True
    )
    assignment_id: Mapped[str | None] = mapped_column(
        ForeignKey("assignments.assignment_id")
    )
    lease_id: Mapped[str | None] = mapped_column(String(36))
    holder: Mapped[str | None] = mapped_column(String(64))
    acquired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    presence_id: Mapped[str | None] = mapped_column(String(36))


class CommandRow(Base):
    __tablename__ = "fleetlink_commands"
    __table_args__ = (UniqueConstraint("robot_id", "idempotency_key"),)
    command_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    robot_id: Mapped[str] = mapped_column(ForeignKey("robots.robot_id"), index=True)
    assignment_id: Mapped[str | None] = mapped_column(
        ForeignKey("assignments.assignment_id")
    )
    mission_result_applied: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    operator_id: Mapped[str] = mapped_column(String(64))
    lease_id: Mapped[str] = mapped_column(String(36))
    idempotency_key: Mapped[str] = mapped_column(String(128))
    kind: Mapped[str] = mapped_column(String(16))
    target: Mapped[dict | None] = mapped_column(JSON)
    ttl_ms: Mapped[int] = mapped_column(Integer)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    state: Mapped[str] = mapped_column(String(16), index=True)
    reason: Mapped[str | None] = mapped_column(String(256))
    robot_status: Mapped[str | None] = mapped_column(String(16))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditRow(Base):
    __tablename__ = "fleetlink_audit"
    audit_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    robot_id: Mapped[str] = mapped_column(ForeignKey("robots.robot_id"), index=True)
    command_id: Mapped[str | None] = mapped_column(
        ForeignKey("fleetlink_commands.command_id")
    )
    actor: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(64))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    details: Mapped[dict] = mapped_column(JSON)
