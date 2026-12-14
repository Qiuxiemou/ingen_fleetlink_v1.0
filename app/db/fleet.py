"""Week 5 persistent fleet, mission and telemetry models."""

from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.commands import AuditRow, Base, CommandRow


class SiteRow(Base):
    __tablename__ = "sites"
    site_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(128))


class ZoneRow(Base):
    __tablename__ = "zones"
    zone_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.site_id"))
    name: Mapped[str] = mapped_column(String(128))


class WaypointRow(Base):
    __tablename__ = "waypoints"
    waypoint_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    zone_id: Mapped[str] = mapped_column(ForeignKey("zones.zone_id"))
    x: Mapped[float] = mapped_column(Float)
    y: Mapped[float] = mapped_column(Float)


class RobotRow(Base):
    __tablename__ = "robots"
    robot_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    site_id: Mapped[str | None] = mapped_column(ForeignKey("sites.site_id"))
    platform: Mapped[str] = mapped_column(String(16), default="rover")
    capabilities: Mapped[list] = mapped_column(JSON, default=list)
    battery: Mapped[float] = mapped_column(Float, default=0)
    link_state: Mapped[str] = mapped_column(String(16), default="OFFLINE")
    last_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ZoneGrantRow(Base):
    __tablename__ = "robot_zone_grants"
    robot_id: Mapped[str] = mapped_column(
        ForeignKey("robots.robot_id"), primary_key=True
    )
    zone_id: Mapped[str] = mapped_column(ForeignKey("zones.zone_id"), primary_key=True)


class MissionRow(Base):
    __tablename__ = "missions"
    mission_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.site_id"))
    name: Mapped[str] = mapped_column(String(128))
    kind: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="DRAFT")
    required_capabilities: Mapped[list] = mapped_column(
        JSON, default=lambda: ["commands-v1"]
    )
    min_battery: Mapped[float] = mapped_column(Float, default=20)
    current_step: Mapped[int] = mapped_column(Integer, default=0)
    completed_cycles: Mapped[int] = mapped_column(Integer, default=0)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str | None] = mapped_column(String(128))


class MissionStepRow(Base):
    __tablename__ = "mission_steps"
    __table_args__ = (
        UniqueConstraint("mission_id", "step_order", name="uq_mission_step_order"),
        CheckConstraint("step_order >= 0"),
    )
    step_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    mission_id: Mapped[str] = mapped_column(ForeignKey("missions.mission_id"))
    waypoint_id: Mapped[str] = mapped_column(ForeignKey("waypoints.waypoint_id"))
    step_order: Mapped[int] = mapped_column(Integer)
    ttl_ms: Mapped[int] = mapped_column(Integer, default=30000)


class AssignmentRow(Base):
    __tablename__ = "assignments"
    __table_args__ = (
        Index(
            "uq_active_assignment_robot",
            "robot_id",
            unique=True,
            postgresql_where=text("status IN ('ACTIVE', 'PAUSED')"),
            sqlite_where=text("status IN ('ACTIVE', 'PAUSED')"),
        ),
        Index(
            "uq_active_assignment_mission",
            "mission_id",
            unique=True,
            postgresql_where=text("status IN ('ACTIVE', 'PAUSED')"),
            sqlite_where=text("status IN ('ACTIVE', 'PAUSED')"),
        ),
    )
    assignment_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    mission_id: Mapped[str] = mapped_column(ForeignKey("missions.mission_id"))
    robot_id: Mapped[str] = mapped_column(ForeignKey("robots.robot_id"))
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE")
    actor: Mapped[str] = mapped_column(String(64))
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    current_command_id: Mapped[str | None] = mapped_column(String(36))


class TelemetryRow(Base):
    __tablename__ = "telemetry_samples"
    __table_args__ = (
        UniqueConstraint(
            "robot_id", "session_id", "sample_seq", name="uq_telemetry_identity"
        ),
    )
    sample_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    robot_id: Mapped[str] = mapped_column(ForeignKey("robots.robot_id"))
    session_id: Mapped[str] = mapped_column(String(36))
    sample_seq: Mapped[int | None] = mapped_column(Integer)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    x: Mapped[float] = mapped_column(Float)
    y: Mapped[float] = mapped_column(Float)
    theta: Mapped[float] = mapped_column(Float)
    velocity: Mapped[float] = mapped_column(Float)
    battery: Mapped[float] = mapped_column(Float)
    mode: Mapped[str] = mapped_column(String(32))
    replayed: Mapped[bool] = mapped_column(Boolean, default=False)


class EventRow(Base):
    __tablename__ = "events"
    event_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    robot_id: Mapped[str] = mapped_column(ForeignKey("robots.robot_id"))
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    acknowledged_by: Mapped[str | None] = mapped_column(String(64))
    event_type: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSON)


class TelemetryRollupRow(Base):
    __tablename__ = "telemetry_rollups"
    robot_id: Mapped[str] = mapped_column(
        ForeignKey("robots.robot_id"), primary_key=True
    )
    bucket_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), primary_key=True
    )
    sample_count: Mapped[int] = mapped_column(Integer)
    x_sum: Mapped[float] = mapped_column(Float)
    y_sum: Mapped[float] = mapped_column(Float)
    battery_sum: Mapped[float] = mapped_column(Float)
    velocity_sum: Mapped[float] = mapped_column(Float)
    battery_min: Mapped[float] = mapped_column(Float)
    battery_max: Mapped[float] = mapped_column(Float)


class RetentionPolicyRow(Base):
    __tablename__ = "retention_policies"
    platform: Mapped[str] = mapped_column(String(16), primary_key=True)
    raw_days: Mapped[int] = mapped_column(Integer, default=7)
    rollup_days: Mapped[int] = mapped_column(Integer, default=90)
    __table_args__ = (CheckConstraint("raw_days > 0 AND rollup_days >= raw_days"),)


# All non-constraint indexes are created in the third migration for measured comparisons.
QUERY_INDEXES = [
    Index(
        "ix_command_robot_time",
        CommandRow.robot_id,
        CommandRow.issued_at,
        CommandRow.command_id,
    ),
    Index("ix_audit_robot_time", AuditRow.robot_id, AuditRow.at, AuditRow.audit_id),
    Index(
        "ix_telemetry_robot_time",
        TelemetryRow.robot_id,
        TelemetryRow.captured_at,
        TelemetryRow.sample_id,
    ),
    Index(
        "ix_telemetry_captured_brin", TelemetryRow.captured_at, postgresql_using="brin"
    ),
    Index(
        "ix_missions_site_time",
        MissionRow.site_id,
        MissionRow.created_at,
        MissionRow.mission_id,
    ),
    Index(
        "ix_missions_status_time",
        MissionRow.status,
        MissionRow.created_at,
        MissionRow.mission_id,
    ),
    Index(
        "ix_assignments_robot_mission", AssignmentRow.robot_id, AssignmentRow.mission_id
    ),
    Index(
        "ix_events_robot_time",
        EventRow.robot_id,
        EventRow.captured_at,
        EventRow.event_id,
    ),
]


class RuleRow(Base):
    __tablename__ = "alert_rules"
    rule_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    config: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    runtime: Mapped[dict] = mapped_column(JSON, default=dict)


Index("ix_events_recent", EventRow.captured_at, EventRow.event_id)
