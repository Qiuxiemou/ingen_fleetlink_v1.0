"""Evaluate state episodes and discrete events in a single database transaction."""

from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.fleet import (
    AssignmentRow,
    EventRow,
    MissionRow,
    RetentionPolicyRow,
    RobotRow,
    RuleRow,
)
from app.models.protocol import RobotID
from app.services import missions
from app.services.commands import Conflict, utc


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    kind: Literal[
        "LOW_BATTERY",
        "LINK_DEGRADED",
        "MISSION_OFFLINE",
        "STEP_STALLED",
        "COMMAND_EXPIRED",
        "INTERACTION_STARTED",
    ]
    severity: Literal["info", "warning", "critical"] = "warning"
    site_id: RobotID | None = None
    robot_id: RobotID | None = None
    platform: Literal["rover", "fari"] | None = None
    battery_percent: float = Field(20, ge=0, le=100)
    expected_seconds: float = Field(30, gt=0, le=86400)
    duration_seconds: float = Field(0, ge=0, le=86400)
    cooldown_seconds: float = Field(60, ge=0, le=604800)
    enabled: bool = True


def save(rule_id: str, policy: Policy | None, create: bool = False):
    missions.store.ensure()
    with Session(missions.store.engine) as db, db.begin():
        row = db.get(RuleRow, rule_id, with_for_update=True)
        if row and create:
            raise Conflict("RULE_EXISTS", "Choose a different rule ID")
        if not policy:
            if not row:
                raise Conflict("UNKNOWN_RULE", "Rule not found")
            db.delete(row)
            return {"removed": rule_id}
        if not row:
            row = RuleRow(rule_id=rule_id)
            db.add(row)
        if row.config != policy.model_dump():
            row.config = policy.model_dump()
            row.created_at = datetime.now(UTC)
            row.runtime = {}
        return {"rule_id": rule_id, "config": row.config}


def visible(db: Session, event: EventRow, now: datetime) -> bool:
    robot = db.get(RobotRow, event.robot_id)
    policy = db.get(RetentionPolicyRow, robot.platform) if robot else None
    return utc(event.captured_at) >= now - timedelta(
        days=policy.raw_days if policy else 7
    )


def acknowledge(event_id: str, actor: str):
    missions.store.ensure()
    with Session(missions.store.engine) as db, db.begin():
        row = db.get(EventRow, event_id, with_for_update=True)
        now = datetime.now(UTC)
        if not row or not visible(db, row, now):
            raise Conflict("UNKNOWN_EVENT", "Event not available")
        if row.acknowledged_at is None:
            row.acknowledged_at = now
            row.acknowledged_by = actor
        return missions.view(row)


def evaluate(db: Session, live: dict, now: datetime):
    rules = list(
        db.scalars(select(RuleRow).order_by(RuleRow.rule_id).with_for_update())
    )
    if not rules:
        return
    active = {
        a.robot_id: m
        for a, m in db.execute(
            select(AssignmentRow, MissionRow)
            .join(MissionRow)
            .where(AssignmentRow.status == "ACTIVE")
        )
    }
    robots = list(
        db.scalars(
            select(RobotRow).where(RobotRow.robot_id.in_(set(live) | set(active)))
        )
    )
    t = now.timestamp()
    for rule in rules:
        p = Policy(**rule.config)
        if not p.enabled:
            continue
        state = dict(rule.runtime)
        discrete = p.kind in ("COMMAND_EXPIRED", "INTERACTION_STARTED")
        sources: dict[str, list[EventRow]] = {}
        if discrete:
            # Look back across transaction boundaries. The receipt excludes duplicates.
            start = max(
                utc(rule.created_at),
                datetime.fromtimestamp(
                    state.get("@scan", utc(rule.created_at).timestamp()), UTC
                )
                - timedelta(seconds=10 + p.duration_seconds),
            )
            for e in db.scalars(
                select(EventRow)
                .where(
                    EventRow.event_type == p.kind,
                    EventRow.captured_at >= start,
                    EventRow.captured_at <= now - timedelta(seconds=p.duration_seconds),
                )
                .order_by(EventRow.captured_at, EventRow.event_id)
            ):
                if visible(db, e, now):
                    sources.setdefault(e.robot_id, []).append(e)
            state["@scan"] = t
        targets = {r.robot_id: r for r in robots}
        for rid in sources:
            if rid not in targets:
                robot = db.get(RobotRow, rid)
                if robot:
                    targets[rid] = robot
        for rid, before in list(state.items()):
            if isinstance(before, dict) and rid not in targets:
                if t >= before.get("until", 0):
                    state.pop(rid)
                else:
                    state[rid] = {"until": before["until"]}
        for rid, r in targets.items():
            if (
                (p.robot_id and rid != p.robot_id)
                or (p.site_id and r.site_id != p.site_id)
                or (p.platform and r.platform != p.platform)
            ):
                state.pop(rid, None)
                continue
            prev = dict(state.get(rid, {}))
            obs = live.get(rid, {})
            link = obs.get("state", "OFFLINE")
            mission = active.get(rid)
            key: str = p.kind
            if discrete:
                # Retain receipts only for events in the overlap window.
                seen = set(prev.get("seen", []))
                batch = sources.get(rid, [])
                for source in batch:
                    if source.event_id in seen or t < prev.get("until", 0):
                        continue
                    db.add(
                        EventRow(
                            event_id=str(uuid4()),
                            robot_id=rid,
                            captured_at=now,
                            event_type="ALERT",
                            payload={
                                "rule_id": rule.rule_id,
                                "kind": p.kind,
                                "severity": p.severity,
                                "source_id": source.event_id,
                                "mission_id": mission.mission_id if mission else None,
                            },
                        )
                    )
                    prev["until"] = t + p.cooldown_seconds
                if batch or t < prev.get("until", 0):
                    state[rid] = {
                        "seen": [s.event_id for s in batch],
                        "until": prev.get("until", 0),
                    }
                else:
                    state.pop(rid, None)
                continue
            elif key == "LOW_BATTERY":
                match = (
                    obs.get("battery") is not None
                    and obs["battery"] < p.battery_percent
                    and link != "OFFLINE"
                )
            elif key == "LINK_DEGRADED":
                match = link == "DEGRADED"
            elif key == "MISSION_OFFLINE":
                match = mission is not None and link == "OFFLINE"
            else:
                match = bool(
                    mission
                    and (now - utc(mission.updated_at)).total_seconds()
                    >= p.expected_seconds
                )
            if mission and key in ("MISSION_OFFLINE", "STEP_STALLED"):
                key += f"/{mission.mission_id}/{mission.version}"
            if not match:
                prev.pop("episode", None)
                prev.pop("since", None)
                prev.pop("fired", None)
            else:
                if prev.get("episode") != key:
                    prev.update(episode=key, since=t, fired=False)
                if (
                    not prev.get("fired")
                    and t >= prev["since"] + p.duration_seconds
                    and t >= prev.get("until", 0)
                ):
                    db.add(
                        EventRow(
                            event_id=str(uuid4()),
                            robot_id=rid,
                            captured_at=now,
                            event_type="ALERT",
                            payload={
                                "rule_id": rule.rule_id,
                                "kind": p.kind,
                                "severity": p.severity,
                                "source_id": None,
                                "mission_id": mission.mission_id if mission else None,
                            },
                        )
                    )
                    prev.update(fired=True, until=t + p.cooldown_seconds)
            if prev:
                state[rid] = prev
            else:
                state.pop(rid, None)
        if state != rule.runtime:
            rule.runtime = state
