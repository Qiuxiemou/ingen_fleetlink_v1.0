"""Authenticated operator stream. A client grants one frame of credit at a time."""

import asyncio
import logging
import time
from datetime import UTC, datetime
from uuid import uuid4

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.control import Operator, authenticate, presence, storage_call
from app.api.missions import Cursor, Limit, time_range
from app.core import metrics
from app.core.config import settings
from app.core.logging import correlation
from app.db.commands import AuditRow, CommandRow, LeaseRow
from app.db.fleet import (
    AssignmentRow,
    EventRow,
    MissionRow,
    MissionStepRow,
    RetentionPolicyRow,
    RobotRow,
    WaypointRow,
)
from app.models.protocol import RobotID, Timestamp
from app.services import alerts, commands, history, missions
from app.services.link_predictor import at_risk
from app.services.missions import view
from app.services.robots import registry

router = APIRouter(prefix="/v1", tags=["console"])
logger = logging.getLogger("fleetlink.console")


@router.get("/rules")
async def rules(operator: Operator, limit: Limit = 50, cursor: Cursor = None):
    page = await storage_call(history.listing, "rules", {}, limit, cursor)
    for r in page["items"]:
        r.pop("runtime")
    return page


@router.post("/rules", status_code=201)
async def create(policy: alerts.Policy, operator: Operator):
    return await storage_call(alerts.save, str(uuid4()), policy, True)


@router.put("/rules/{rule_id}")
async def put(rule_id: RobotID, policy: alerts.Policy, operator: Operator):
    return await storage_call(alerts.save, rule_id, policy)


@router.delete("/rules/{rule_id}")
async def remove(rule_id: RobotID, operator: Operator):
    return await storage_call(alerts.save, rule_id, None)


@router.get("/events")
async def events(
    operator: Operator,
    robot_id: RobotID | None = None,
    event_type: str | None = None,
    start: Timestamp | None = None,
    end: Timestamp | None = None,
    limit: Limit = 50,
    cursor: Cursor = None,
):
    time_range(start, end)
    return await storage_call(
        history.listing,
        "events",
        {"robot_id": robot_id, "event_type": event_type, "start": start, "end": end},
        limit,
        cursor,
    )


@router.post("/events/{event_id}/acknowledge")
async def acknowledge(event_id: RobotID, operator: Operator):
    return await storage_call(alerts.acknowledge, event_id, operator)


class Subscription(BaseModel):
    site_id: RobotID | None = None
    robot_ids: list[RobotID] = Field(default_factory=list, max_length=500)


def observations() -> dict:
    result = {}
    for rid, r in registry.robots.items():
        data = r.telemetry
        result[rid] = {
            "robot_id": rid,
            "platform": r.platform,
            "capabilities": r.capabilities,
            "state": r.quality.update(r.connected),
            "rtt": r.quality.rtt_ms,
            "received_at": r.telemetry_received_at,
            "sent_at": r.telemetry_sent_at,
            "telemetry": data.model_dump() if data else None,
            "battery": (
                data.battery
                if data
                else r.latest_event.battery if r.latest_event else None
            ),
        }
        if (
            settings.link_predictor_enabled
            and result[rid]["state"] != "OFFLINE"
            and r.quality.rtt_ms is not None
            and data is not None
            and data.buffer_depth is not None
        ):
            result[rid]["link_at_risk"] = at_risk(
                r.quality.features(time.monotonic(), data.buffer_depth)
            )
    return result


def snapshot(live: dict, subscribed: bool) -> dict:
    missions.store.ensure()
    now = datetime.now(UTC)
    with Session(missions.store.engine) as db, db.begin():
        alerts.evaluate(db, live, now)
        if not subscribed:
            return {}
        for robot in db.scalars(
            select(RobotRow).where(RobotRow.robot_id.in_(live.keys()))
        ):
            live[robot.robot_id]["site_id"] = robot.site_id
        for lease in db.scalars(
            select(LeaseRow).where(
                LeaseRow.robot_id.in_(live.keys()),
                LeaseRow.expires_at > now,
                LeaseRow.assignment_id.is_(None),
            )
        ):
            live[lease.robot_id]["lease"] = {
                "holder": lease.holder,
                "expires_at": lease.expires_at,
            }
        board = {}
        for m, a in db.execute(
            select(MissionRow, AssignmentRow)
            .outerjoin(AssignmentRow)
            .where(
                MissionRow.status.in_(["RUNNING", "PAUSED", "DRAFT", "QUEUED"])
                | AssignmentRow.robot_id.in_(live.keys())
            )
            .order_by(MissionRow.updated_at.desc())
            .limit(100)
        ):
            board[m.mission_id] = {
                **view(m),
                "robot_id": a.robot_id if a else None,
                "path": [],
            }
        for step, wp in db.execute(
            select(MissionStepRow, WaypointRow)
            .join(WaypointRow)
            .where(MissionStepRow.mission_id.in_(board.keys()))
            .order_by(MissionStepRow.step_order)
        ):
            board[step.mission_id]["path"].append([wp.x, wp.y])
        policies = {
            p.platform: p.raw_days for p in db.scalars(select(RetentionPolicyRow))
        }
        recent = [
            view(e)
            for e in db.scalars(
                select(EventRow)
                .where(EventRow.robot_id.in_(live.keys()))
                .order_by(EventRow.captured_at.desc())
                .limit(100)
            )
            if (now - commands.utc(e.captured_at)).total_seconds()
            <= 86400 * policies.get(live[e.robot_id]["platform"], 7)
        ]
        cmds = {
            c.command_id: {**commands.store.command_view(c), "trail": []}
            for c in db.scalars(
                select(CommandRow)
                .where(CommandRow.robot_id.in_(live.keys()))
                .order_by(CommandRow.issued_at.desc())
                .limit(50)
            )
        }
        for audit in db.scalars(
            select(AuditRow)
            .where(
                AuditRow.command_id.in_(cmds.keys()),
                AuditRow.action == "COMMAND_TRANSITION",
            )
            .order_by(AuditRow.audit_id)
        ):
            if audit.command_id:
                cmds[audit.command_id]["trail"].append(audit.details["to"])
        from fastapi.encoders import jsonable_encoder

        return jsonable_encoder(
            {
                "robots": list(live.values()),
                "missions": list(board.values()),
                "events": recent,
                "commands": list(cmds.values()),
                "sampled_at": now,
            }
        )


def filtered(frame: dict, sub: Subscription) -> dict:
    robots = [
        r
        for r in frame["robots"]
        if (not sub.site_id or r.get("site_id") == sub.site_id)
        and (not sub.robot_ids or r["robot_id"] in sub.robot_ids)
    ]
    ids = {r["robot_id"] for r in robots}
    return {
        "robots": robots,
        "missions": [
            m
            for m in frame["missions"]
            if (not sub.site_id or m["site_id"] == sub.site_id)
            and (not sub.robot_ids or m["robot_id"] in ids)
        ],
        "events": [e for e in frame["events"] if e["robot_id"] in ids],
        "commands": [c for c in frame["commands"] if c["robot_id"] in ids],
        "sampled_at": frame["sampled_at"],
        "server_ms": datetime.now(UTC).timestamp() * 1000,
    }


class Feed:
    def __init__(self) -> None:
        self.latest: dict = {}
        self.clients = 0
        self.changed = asyncio.Condition()
        self.sequence = 0

    async def publish(self, frame: dict):
        async with self.changed:
            self.latest = frame
            self.sequence += 1
            self.changed.notify_all()

    async def next_frame(self, after: int, sub: Subscription):
        async with self.changed:
            await self.changed.wait_for(
                lambda: self.sequence > after and bool(self.latest)
            )
            return {**filtered(self.latest, sub), "sequence": self.sequence}

    async def run(self):
        while True:
            if settings.fleet_store_enabled:
                try:
                    frame = await asyncio.to_thread(
                        snapshot, observations(), bool(self.clients)
                    )
                    if frame:
                        await self.publish(frame)
                except SQLAlchemyError:
                    logger.warning("Console database unavailable", exc_info=True)
            await asyncio.sleep(0.12 if self.clients else 0.4)


@router.websocket("/console")
async def console(ws: WebSocket):
    await ws.accept()
    feed: Feed = ws.app.state.feed
    operator = None
    identity = uuid4()
    correlation.set(str(identity))
    joined = False
    try:
        async with asyncio.timeout(5):
            hello = await ws.receive_json()
        if not isinstance(hello, dict) or not settings.fleet_store_enabled:
            raise ValueError
        operator = authenticate("Bearer " + str(hello.get("token", "")))
        sub = Subscription.model_validate(hello)
        control = bool(hello.get("control", False))
        if control:
            if operator in presence:
                await ws.close(1008, "Operator already connected")
                return
            presence[operator] = identity
        feed.clients += 1
        joined = True
        seq = feed.sequence
        while True:
            async with asyncio.timeout(10):
                data = await feed.next_frame(seq, sub)
                seq = data["sequence"]
                await ws.send_json({**data, "operator": operator, "control": control})
                sampled = datetime.fromisoformat(data["sampled_at"])
                metrics.fanout.observe(
                    max(0, (datetime.now(UTC) - sampled).total_seconds())
                )
                ack = await ws.receive_json()
                if not isinstance(ack, dict) or ack.get("ack") != seq:
                    raise ValueError
                if "subscribe" in ack:
                    sub = Subscription.model_validate(ack["subscribe"])
    except TimeoutError:
        await ws.close(1013, "Session timed out")
    except (ValueError, ValidationError, HTTPException):
        await ws.close(1008, "Invalid session or timeout")
    except WebSocketDisconnect:
        pass
    finally:
        if joined:
            feed.clients -= 1
            if not feed.clients:
                feed.latest = {}
        if operator and presence.get(operator) == identity:
            presence.pop(operator, None)
            try:
                await asyncio.to_thread(
                    commands.store.disconnect_operator, operator, str(identity)
                )
            except SQLAlchemyError:
                logger.warning("Lease cleanup deferred to expiry")
