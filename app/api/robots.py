import time
from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.api.control import Operator, presence, require_presence, storage_call
from app.models.control import AuditEvent, CommandView, LeaseView
from app.models.protocol import (
    LeaseRequest,
    RobotEvent,
    RobotID,
    SubmitCommand,
    Telemetry,
)
from app.services import commands
from app.services.link_quality import LinkState
from app.services.robots import RobotSession, registry


class LinkMetrics(BaseModel):
    state: LinkState
    rtt_ewma_ms: float | None
    jitter_ms: float
    observed_gap_ratio: float
    heartbeat_age_seconds: float
    telemetry_staleness_seconds: float | None
    last_sample_seq: int
    replayed_samples: int
    duplicate_samples: int
    missing_samples: int
    resumptions: int
    command_rtt_ms: list[float]


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetail
    request_id: str


class RobotView(BaseModel):
    robot_id: RobotID
    session_id: UUID
    link_state: Literal["connected", "disconnected"]
    last_seen: datetime
    capabilities: list[str]
    link: LinkMetrics
    platform: str
    executing_command_id: UUID | None


class LatestTelemetry(BaseModel):
    robot_id: RobotID
    session_id: UUID
    sent_at: datetime
    received_at: datetime
    telemetry: Telemetry


router = APIRouter(
    prefix="/v1/robots",
    tags=["robots"],
    responses={
        401: {
            "model": ErrorResponse,
            "description": "Operator authentication required",
        },
        409: {
            "model": ErrorResponse,
            "description": "Lease, capability, or idempotency conflict",
        },
        422: {"model": ErrorResponse, "description": "Invalid request"},
        503: {"model": ErrorResponse, "description": "Command storage unavailable"},
    },
)
NOT_FOUND = {"model": ErrorResponse, "description": "Unknown robot or missing sample"}


def robot_view(session: RobotSession) -> RobotView:
    return RobotView(
        robot_id=session.robot_id,
        session_id=session.session_id,
        link_state="connected" if session.connected else "disconnected",
        last_seen=session.last_seen,
        capabilities=session.capabilities,
        platform=session.platform,
        executing_command_id=session.executing_command_id,
        link=LinkMetrics(
            state=session.quality.update(session.connected),
            rtt_ewma_ms=session.quality.rtt_ms,
            jitter_ms=session.quality.jitter_ms,
            observed_gap_ratio=session.quality.observed_gap_ratio,
            heartbeat_age_seconds=max(
                0, time.monotonic() - session.quality.last_heartbeat
            ),
            telemetry_staleness_seconds=(
                max(
                    0,
                    (
                        datetime.now(session.telemetry_sent_at.tzinfo)
                        - session.telemetry_sent_at
                    ).total_seconds(),
                )
                if session.telemetry_sent_at
                else None
            ),
            last_sample_seq=session.last_sample_seq,
            replayed_samples=session.replayed_samples,
            duplicate_samples=session.duplicate_samples,
            missing_samples=session.missing_samples,
            resumptions=session.resumptions,
            command_rtt_ms=session.command_rtt_ms,
        ),
    )


def require_robot(robot_id: str) -> RobotSession:
    robot = registry.robots.get(robot_id)
    if robot is None:
        raise HTTPException(
            404, detail={"code": "ROBOT_NOT_FOUND", "message": "Unknown robot"}
        )
    return robot


@router.get("")
async def list_robots() -> list[RobotView]:
    """List robots seen since this process started, sorted by ID."""
    return [robot_view(registry.robots[key]) for key in sorted(registry.robots)]


@router.get("/{robot_id}", responses={404: NOT_FOUND})
async def get_robot(robot_id: RobotID) -> RobotView:
    """Return the current or most recent session and transport link state."""
    return robot_view(require_robot(robot_id))


@router.get(
    "/{robot_id}/telemetry/latest",
    responses={404: NOT_FOUND},
    response_model_exclude_unset=True,
)
async def get_latest_telemetry(robot_id: RobotID) -> LatestTelemetry:
    """Return the last accepted sample in the most recent session."""
    robot = require_robot(robot_id)
    if (
        robot.telemetry is None
        or robot.telemetry_received_at is None
        or robot.telemetry_sent_at is None
    ):
        raise HTTPException(
            404,
            detail={
                "code": "TELEMETRY_NOT_FOUND",
                "message": "No sample in this session",
            },
        )
    return LatestTelemetry(
        robot_id=robot_id,
        session_id=robot.session_id,
        sent_at=robot.telemetry_sent_at,
        received_at=robot.telemetry_received_at,
        telemetry=robot.telemetry,
    )


@router.post(
    "/{robot_id}/commands",
    status_code=202,
    response_model=CommandView,
    responses={404: NOT_FOUND},
)
async def submit_command(
    robot_id: RobotID, command: SubmitCommand, operator: Operator
) -> dict:
    """Queue a leased, idempotent command for at-least-once robot delivery."""
    robot = require_robot(robot_id)
    if "commands-v1" not in robot.capabilities:
        raise HTTPException(
            409,
            detail={
                "code": "COMMANDS_UNSUPPORTED",
                "message": "Robot must support commands-v1",
            },
        )
    if "stop-only" in robot.capabilities and command.command != "STOP":
        raise HTTPException(
            409,
            detail={
                "code": "COMMAND_UNSUPPORTED",
                "message": "Reference client supports STOP",
            },
        )
    require_presence(operator)
    return await storage_call(commands.store.submit, robot_id, operator, command)


@router.get(
    "/{robot_id}/commands/{command_id}",
    responses={404: NOT_FOUND},
    response_model=CommandView,
)
async def get_command(robot_id: RobotID, command_id: UUID, operator: Operator) -> dict:
    row = await storage_call(commands.store.get, robot_id, command_id)
    if row is None:
        raise HTTPException(
            404, detail={"code": "COMMAND_NOT_FOUND", "message": "Unknown command"}
        )
    return row


@router.post("/{robot_id}/lease", response_model=LeaseView)
async def acquire_or_renew_lease(
    robot_id: RobotID, request: LeaseRequest, operator: Operator
) -> dict:
    """Acquire exclusive control, or renew the current holder's lease."""
    require_robot(robot_id)
    require_presence(operator)
    return await storage_call(
        commands.store.lease,
        robot_id,
        operator,
        request.ttl_seconds,
        False,
        str(presence[operator]),
    )


@router.delete("/{robot_id}/lease", response_model=LeaseView)
async def release_lease(robot_id: RobotID, operator: Operator) -> dict:
    require_robot(robot_id)
    return await storage_call(commands.store.lease, robot_id, operator, 0, True)


@router.get("/{robot_id}/audit", response_model=list[AuditEvent])
async def get_audit(
    robot_id: RobotID, operator: Operator, after: int = 0
) -> list[dict]:
    return await storage_call(commands.store.audit, robot_id, after)


@router.get("/{robot_id}/events/latest")
async def latest_event(robot_id: RobotID) -> RobotEvent:
    robot = require_robot(robot_id)
    if robot.latest_event is None:
        raise HTTPException(
            404, detail={"code": "EVENT_NOT_FOUND", "message": "No event received"}
        )
    return robot.latest_event
