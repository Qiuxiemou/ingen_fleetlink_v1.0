from typing import Literal, Self

from pydantic import AwareDatetime, Field, model_validator

from app.models.protocol import ProtocolModel, RobotID


class SiteInput(ProtocolModel):
    name: str = Field(min_length=1, max_length=128)


class ZoneInput(SiteInput):
    site_id: RobotID


class WaypointInput(ProtocolModel):
    zone_id: RobotID
    x: float
    y: float


class RobotProvision(ProtocolModel):
    site_id: RobotID
    zone_ids: list[RobotID] = Field(default_factory=list, max_length=100)


class StepInput(ProtocolModel):
    waypoint_id: RobotID
    ttl_ms: int = Field(default=30000, ge=10, le=60000)


class MissionInput(SiteInput):
    site_id: RobotID
    kind: Literal["PATROL", "ONESHOT"] = "ONESHOT"
    steps: list[StepInput] = Field(min_length=1, max_length=1000)
    required_capabilities: list[str] = Field(
        default_factory=lambda: ["commands-v1"], max_length=32
    )
    min_battery: float = Field(default=20, ge=0, le=100)


class VersionInput(ProtocolModel):
    version: int = Field(ge=1)


class AssignmentInput(VersionInput):
    robot_id: RobotID


class MissionEdit(VersionInput):
    name: str = Field(min_length=1, max_length=128)
    min_battery: float = Field(ge=0, le=100)


class Page(ProtocolModel):
    items: list[dict]
    next_cursor: str | None


class RetentionInput(ProtocolModel):
    raw_days: int = Field(ge=1, le=3650)
    rollup_days: int = Field(ge=1, le=3650)

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.rollup_days < self.raw_days:
            raise ValueError("Rollup retention must cover raw retention")
        return self


class HistoryRange(ProtocolModel):
    start: AwareDatetime
    end: AwareDatetime

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.start >= self.end:
            raise ValueError("start must precede end")
        return self
