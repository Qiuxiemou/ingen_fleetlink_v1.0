"""Signed keyset cursors and a consistent history envelope."""

import base64
import hashlib
import hmac
import json
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, or_, select, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.commands import AuditRow, CommandRow
from app.db.fleet import (
    AssignmentRow,
    EventRow,
    MissionRow,
    MissionStepRow,
    RetentionPolicyRow,
    RobotRow,
    RuleRow,
    SiteRow,
    WaypointRow,
    ZoneRow,
)
from app.services.commands import Conflict
from app.services.missions import store, view

_fallback_secret = secrets.token_urlsafe(32)


def fingerprint(kind: str, filters: dict) -> str:
    return hashlib.sha256(
        json.dumps([kind, filters], sort_keys=True, default=str).encode()
    ).hexdigest()


def encode_cursor(scope: str, values: list) -> str:
    data = json.dumps(
        {"v": 1, "scope": scope, "values": values}, separators=(",", ":"), default=str
    ).encode()
    signature = hmac.digest(
        (settings.cursor_secret or _fallback_secret).encode(), data, "sha256"
    )
    return base64.urlsafe_b64encode(signature + data).decode().rstrip("=")


def decode_cursor(token: str | None, scope: str) -> list | None:
    if not token:
        return None
    try:
        if len(token) > 4096:
            raise ValueError()
        raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
        signature, data = raw[:32], raw[32:]
        if not hmac.compare_digest(
            signature,
            hmac.digest(
                (settings.cursor_secret or _fallback_secret).encode(), data, "sha256"
            ),
        ):
            raise ValueError()
        parsed = json.loads(data)
        if (
            parsed["v"] != 1
            or parsed["scope"] != scope
            or not isinstance(parsed["values"], list)
        ):
            raise ValueError()
        return parsed["values"]
    except (ValueError, KeyError, TypeError, UnicodeError) as exc:
        raise Conflict(
            "INVALID_CURSOR", "Cursor is invalid or belongs to different filters"
        ) from exc


RESOURCES = {
    "rules": (RuleRow, "rule_id", "rule_id"),
    "sites": (SiteRow, "site_id", "site_id"),
    "zones": (ZoneRow, "zone_id", "zone_id"),
    "waypoints": (WaypointRow, "waypoint_id", "waypoint_id"),
    "fleet": (RobotRow, "robot_id", "robot_id"),
    "missions": (MissionRow, "created_at", "mission_id"),
    "assignments": (AssignmentRow, "assigned_at", "assignment_id"),
    "commands": (CommandRow, "issued_at", "command_id"),
    "audit": (AuditRow, "at", "audit_id"),
    "events": (EventRow, "captured_at", "event_id"),
    "steps": (MissionStepRow, "step_order", "step_id"),
}


def listing(
    kind: str, filters: dict, limit: int = 50, cursor: str | None = None
) -> dict:
    store.ensure()
    model, time_name, id_name = RESOURCES[kind]
    time_col, id_col = getattr(model, time_name), getattr(model, id_name)
    scope = fingerprint(kind, filters)
    key = decode_cursor(cursor, scope)
    statement = select(model)
    if kind == "events" and not filters.get("robot_id"):
        # Apply each platform's policy even on the fleet-wide event feed.
        from sqlalchemy import func, literal_column

        statement = (
            statement.join(RobotRow, RobotRow.robot_id == EventRow.robot_id)
            .outerjoin(
                RetentionPolicyRow, RetentionPolicyRow.platform == RobotRow.platform
            )
            .where(
                time_col
                >= datetime.now(UTC).replace(second=0, microsecond=0)
                - func.coalesce(RetentionPolicyRow.raw_days, 7)
                * literal_column("INTERVAL '1 day'")
            )
        )
    if kind == "events" and filters.get("robot_id"):
        with Session(store.engine) as policy_session:
            robot = policy_session.get(RobotRow, filters["robot_id"])
            policy = (
                policy_session.get(RetentionPolicyRow, robot.platform)
                if robot
                else None
            )
            days = policy.raw_days if policy else 7
        statement = statement.where(
            time_col
            >= (datetime.now(UTC) - timedelta(days=days)).replace(
                second=0, microsecond=0
            )
        )
    for name, value in filters.items():
        if value is None:
            continue
        if name == "start":
            statement = statement.where(time_col >= value)
        elif name == "end":
            statement = statement.where(time_col < value)
        elif name == "robot_id" and kind == "missions":
            statement = statement.where(
                MissionRow.mission_id.in_(
                    select(AssignmentRow.mission_id).where(
                        AssignmentRow.robot_id == value
                    )
                )
            )
        else:
            statement = statement.where(getattr(model, name) == value)
    if key:
        value = key[0]
        if time_name.endswith("_at") or time_name == "at":
            value = datetime.fromisoformat(value)
        if id_name == "audit_id":
            key[1] = int(key[1])
        statement = statement.where(
            or_(time_col > value, and_(time_col == value, id_col > key[1]))
        )
    with Session(store.engine) as session:
        rows = list(
            session.scalars(statement.order_by(time_col, id_col).limit(limit + 1))
        )
        more = len(rows) > limit
        rows = rows[:limit]
        token = (
            encode_cursor(
                scope, [getattr(rows[-1], time_name), getattr(rows[-1], id_name)]
            )
            if more
            else None
        )
        return {"items": [view(row) for row in rows], "next_cursor": token}


def telemetry(
    robot_id: str,
    start: datetime,
    end: datetime,
    resolution: str,
    limit: int,
    cursor: str | None,
) -> dict:
    store.ensure()
    scope = fingerprint(
        "telemetry",
        {"robot_id": robot_id, "start": start, "end": end, "resolution": resolution},
    )
    key = decode_cursor(cursor, scope)
    with Session(store.engine) as policy_session:
        robot = policy_session.get(RobotRow, robot_id)
        policy = (
            policy_session.get(RetentionPolicyRow, robot.platform) if robot else None
        )
        days = (
            (policy.rollup_days if resolution == "1m" else policy.raw_days)
            if policy
            else (90 if resolution == "1m" else 7)
        )
    start = max(
        start,
        (datetime.now(UTC) - timedelta(days=days)).replace(second=0, microsecond=0),
    )
    if resolution != "raw":
        seconds = 60 if resolution == "1m" else 10
        start = datetime.fromtimestamp(
            ((start.timestamp() + seconds - 1) // seconds) * seconds, UTC
        )
    if start >= end:
        return {"items": [], "next_cursor": None}
    params = {"robot": robot_id, "start": start, "end": end, "limit": limit + 1}
    if resolution == "raw":
        source = "SELECT sample_id, robot_id, captured_at, received_at, sample_seq, session_id, x, y, theta, velocity, battery, mode, replayed FROM telemetry_samples WHERE robot_id=:robot AND captured_at>=:start AND captured_at<:end"
        where = ""
        if key:
            params.update(
                {"after_time": datetime.fromisoformat(key[0]), "after_id": key[1]}
            )
            where = " WHERE (captured_at, sample_id) > (:after_time, :after_id)"
        sql = f"SELECT * FROM ({source}) history{where} ORDER BY captured_at,sample_id LIMIT :limit"
        id_name = "sample_id"
    else:
        interval = {"10s": "10 seconds", "1m": "1 minute"}[resolution]
        # Whitelisted interval, all caller values remain bound parameters.
        source = f"""SELECT date_bin(INTERVAL '{interval}',captured_at,TIMESTAMPTZ '1970-01-01') AS captured_at,
            count(*) AS sample_count, sum(x) AS x_sum,sum(y) AS y_sum,sum(battery) AS battery_sum,
            sum(velocity) AS velocity_sum,min(battery) AS battery_min,max(battery) AS battery_max
            FROM telemetry_samples WHERE robot_id=:robot AND captured_at>=:start AND captured_at<:end GROUP BY 1"""
        if resolution == "1m":
            # Only complete minute buckets are returned from stored rollups. API aligns bounds.
            source += """ UNION ALL SELECT bucket_at AS captured_at,sample_count,x_sum,y_sum,battery_sum,
                velocity_sum,battery_min,battery_max FROM telemetry_rollups
                WHERE robot_id=:robot AND bucket_at>=:start AND bucket_at<:end"""
        where = ""
        if key:
            params["after_time"] = datetime.fromisoformat(key[0])
            where = " WHERE captured_at > :after_time"
        sql = f"""SELECT captured_at,sum(sample_count)::bigint AS sample_count,
            sum(x_sum)/sum(sample_count) AS x, sum(y_sum)/sum(sample_count) AS y,
            sum(battery_sum)/sum(sample_count) AS battery, sum(velocity_sum)/sum(sample_count) AS velocity,
            min(battery_min) AS battery_min,max(battery_max) AS battery_max
            FROM ({source}) history{where} GROUP BY captured_at ORDER BY captured_at LIMIT :limit"""
        id_name = None
    with store.engine.connect() as connection:
        rows = [dict(row) for row in connection.execute(text(sql), params).mappings()]
    more, rows = len(rows) > limit, rows[:limit]
    token = (
        encode_cursor(
            scope,
            [rows[-1]["captured_at"].isoformat(), rows[-1][id_name] if id_name else ""],
        )
        if more
        else None
    )
    return {"items": rows, "next_cursor": token}
