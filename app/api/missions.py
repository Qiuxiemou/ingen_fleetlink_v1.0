from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy.exc import IntegrityError

from app.api.control import Operator, storage_call
from app.core import metrics
from app.db.fleet import RetentionPolicyRow, SiteRow, WaypointRow, ZoneRow
from app.models.fleet import (
    AssignmentInput,
    MissionEdit,
    MissionInput,
    Page,
    RetentionInput,
    RobotProvision,
    SiteInput,
    VersionInput,
    WaypointInput,
    ZoneInput,
)
from app.models.protocol import RobotID, Timestamp
from app.services import history, missions

router = APIRouter(prefix="/v1", tags=["missions and history"])
Limit = Annotated[int, Query(ge=1, le=200)]
Cursor = Annotated[str | None, Query(max_length=4096)]


async def call(method, *args):
    try:
        return await storage_call(method, *args)
    except HTTPException as exc:
        if exc.status_code == 409 and method == missions.store.assign:
            metrics.conflicts.inc()
        raise
    except IntegrityError as exc:
        raise HTTPException(
            409,
            detail={
                "code": "REFERENCE_CONFLICT",
                "message": "Conflicting identity or reference",
            },
        ) from exc


def time_range(start: datetime | None, end: datetime | None):
    if start is not None and end is not None and start >= end:
        raise HTTPException(
            422, detail={"code": "INVALID_RANGE", "message": "start must precede end"}
        )


@router.put("/sites/{site_id}")
async def put_site(site_id: RobotID, request: SiteInput, operator: Operator):
    return await call(missions.store.put, SiteRow, site_id, request.model_dump())


@router.put("/zones/{zone_id}")
async def put_zone(zone_id: RobotID, request: ZoneInput, operator: Operator):
    return await call(missions.store.put, ZoneRow, zone_id, request.model_dump())


@router.put("/waypoints/{waypoint_id}")
async def put_waypoint(
    waypoint_id: RobotID, request: WaypointInput, operator: Operator
):
    return await call(
        missions.store.put, WaypointRow, waypoint_id, request.model_dump()
    )


@router.put("/fleet/robots/{robot_id}")
async def provision_robot(
    robot_id: RobotID, request: RobotProvision, operator: Operator
):
    return await call(missions.store.provision, robot_id, request)


@router.get("/sites", response_model=Page)
async def sites(operator: Operator, limit: Limit = 50, cursor: Cursor = None):
    return await call(history.listing, "sites", {}, limit, cursor)


@router.get("/zones", response_model=Page)
async def zones(
    operator: Operator,
    site_id: str | None = None,
    limit: Limit = 50,
    cursor: Cursor = None,
):
    return await call(history.listing, "zones", {"site_id": site_id}, limit, cursor)


@router.get("/waypoints", response_model=Page)
async def waypoints(
    operator: Operator,
    zone_id: str | None = None,
    limit: Limit = 50,
    cursor: Cursor = None,
):
    return await call(history.listing, "waypoints", {"zone_id": zone_id}, limit, cursor)


@router.get("/fleet/robots", response_model=Page)
async def fleet(
    operator: Operator,
    site_id: str | None = None,
    limit: Limit = 50,
    cursor: Cursor = None,
):
    return await call(history.listing, "fleet", {"site_id": site_id}, limit, cursor)


@router.post("/missions", status_code=201)
async def create_mission(request: MissionInput, operator: Operator):
    return await call(missions.store.create, request)


@router.get("/missions", response_model=Page)
async def list_missions(
    operator: Operator,
    site_id: str | None = None,
    robot_id: str | None = None,
    status: (
        Literal[
            "DRAFT", "QUEUED", "RUNNING", "PAUSED", "SUCCEEDED", "FAILED", "CANCELLED"
        ]
        | None
    ) = None,
    start: Timestamp | None = None,
    end: Timestamp | None = None,
    limit: Limit = 50,
    cursor: Cursor = None,
):
    time_range(start, end)
    return await call(
        history.listing,
        "missions",
        {
            "site_id": site_id,
            "robot_id": robot_id,
            "status": status,
            "start": start,
            "end": end,
        },
        limit,
        cursor,
    )


@router.get("/missions/{mission_id}")
async def get_mission(mission_id: str, operator: Operator):
    return await call(missions.store.get_mission, mission_id)


@router.patch("/missions/{mission_id}")
async def edit_mission(mission_id: str, request: MissionEdit, operator: Operator):
    return await call(
        missions.store.edit,
        mission_id,
        request.version,
        request.name,
        request.min_battery,
    )


@router.post("/missions/{mission_id}/assign", status_code=201)
async def assign(mission_id: str, request: AssignmentInput, operator: Operator):
    return await call(
        missions.store.assign, mission_id, request.robot_id, request.version, operator
    )


@router.post("/missions/auto-assign", response_model=Page)
async def auto_assign(operator: Operator):
    items = await call(missions.store.auto_assign, operator)
    return {"items": items, "next_cursor": None}


@router.post("/missions/{mission_id}/{action}")
async def mission_action(
    mission_id: str,
    action: Literal["queue", "pause", "resume", "cancel"],
    request: VersionInput,
    operator: Operator,
):
    return await call(
        missions.store.action, mission_id, action, request.version, operator
    )


@router.get("/assignments", response_model=Page)
async def assignments(
    operator: Operator,
    robot_id: str | None = None,
    mission_id: str | None = None,
    limit: Limit = 50,
    cursor: Cursor = None,
):
    return await call(
        history.listing,
        "assignments",
        {"robot_id": robot_id, "mission_id": mission_id},
        limit,
        cursor,
    )


@router.get("/history/robots/{robot_id}/telemetry", response_model=Page)
async def telemetry(
    robot_id: RobotID,
    operator: Operator,
    start: Timestamp,
    end: Timestamp,
    resolution: Literal["raw", "10s", "1m"] = "raw",
    limit: Limit = 50,
    cursor: Cursor = None,
):
    time_range(start, end)
    if resolution != "raw":
        seconds = 60 if resolution == "1m" else 10
        if start.timestamp() % seconds or end.timestamp() % seconds:
            raise HTTPException(
                422,
                detail={
                    "code": "UNALIGNED_BUCKET_RANGE",
                    "message": "Align start and end to the selected UTC bucket boundaries",
                },
            )
    return await call(
        history.telemetry, robot_id, start, end, resolution, limit, cursor
    )


@router.get("/history/robots/{robot_id}/{resource}", response_model=Page)
async def robot_history(
    robot_id: RobotID,
    resource: Literal["commands", "audit", "events"],
    operator: Operator,
    start: Timestamp | None = None,
    end: Timestamp | None = None,
    limit: Limit = 50,
    cursor: Cursor = None,
):
    time_range(start, end)
    return await call(
        history.listing,
        resource,
        {"robot_id": robot_id, "start": start, "end": end},
        limit,
        cursor,
    )


@router.put("/retention/policies/{platform}")
async def retention_policy(
    platform: Literal["rover", "fari"], request: RetentionInput, operator: Operator
):
    return await call(
        missions.store.put, RetentionPolicyRow, platform, request.model_dump()
    )
