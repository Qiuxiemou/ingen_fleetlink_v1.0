import asyncio
import hmac
import json
import logging
import time
from asyncio import timeout, to_thread
from copy import copy
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.api.control import active_operators
from app.core import metrics
from app.core.config import settings
from app.core.logging import correlation
from app.db import database
from app.models.protocol import (
    MAX_MESSAGE_BYTES,
    VERSION,
    Command,
    CommandAck,
    CommandResult,
    Envelope,
    HeartbeatAck,
    Hello,
    MessageType,
    ProtocolError,
    ProtocolModel,
    RobotEvent,
    SafetyStatus,
    StateSnapshot,
    Telemetry,
    TelemetryAck,
    Welcome,
)
from app.services import commands, missions
from app.services.commands import OUTCOMES, Conflict
from app.services.link_quality import OFFLINE_SECONDS
from app.services.robots import RobotSession, registry

router = APIRouter()
logger = logging.getLogger("fleetlink.gateway")

ROBOT_PAYLOADS: dict[MessageType, type[BaseModel]] = {
    MessageType.HEARTBEAT: ProtocolModel,
    MessageType.TELEMETRY: Telemetry,
    MessageType.COMMAND_ACK: CommandAck,
    MessageType.COMMAND_RESULT: CommandResult,
    MessageType.HEARTBEAT_ACK: HeartbeatAck,
    MessageType.EVENT: RobotEvent,
}


class LinkError(Exception):
    def __init__(self, code: str, message: str, expected_seq: int | None = None):
        super().__init__(message)
        self.code = code
        self.expected_seq = expected_seq


class Link:
    def __init__(self, socket: WebSocket):
        self.socket = socket
        self.inbox: asyncio.Queue[tuple[Envelope, BaseModel] | Exception] = (
            asyncio.Queue(8)
        )
        self.reader: asyncio.Task[None] | None = None
        self.session: RobotSession | None = None
        self.session_generation = -1
        self.robot_id: str | None = None
        self.send_seq = 0
        self.expected_seq = 1
        self.pending_heartbeats: dict[int, float] = {}
        self.next_heartbeat = time.monotonic()
        self.pending_commands: dict[object, float] = {}
        self.next_dispatch = 0.0
        self.lease_end: datetime | None = None
        self.lease_id: str | None = None
        self.safety_sent = False

    async def receive(self) -> Envelope:
        event = await self.socket.receive()
        if event["type"] == "websocket.disconnect":
            raise WebSocketDisconnect(event["code"])
        raw = event.get("text")
        if raw is None:
            raise LinkError("TEXT_REQUIRED", "Send a JSON text message")
        if len(raw.encode("utf-8")) > MAX_MESSAGE_BYTES:
            raise LinkError("MESSAGE_TOO_LARGE", "Maximum size is 16384 UTF-8 bytes")
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError) as exc:
            raise LinkError("MALFORMED_JSON", "Invalid JSON") from exc
        if not isinstance(data, dict):
            raise LinkError("INVALID_ENVELOPE", "Expected a JSON object")
        version = data.get("protocol_version")
        if type(version) is int and version != VERSION:
            raise LinkError("UNSUPPORTED_VERSION", "Supported protocol version is 1")
        kind = data.get("msg_type")
        if isinstance(kind, str) and kind not in MessageType._value2member_map_:
            raise LinkError("UNKNOWN_MESSAGE_TYPE", "Unrecognized message type")
        try:
            message = Envelope.model_validate(data)
        except ValidationError as exc:
            raise LinkError("INVALID_ENVELOPE", "Invalid envelope fields") from exc
        return message

    async def send(
        self, kind: MessageType, payload: BaseModel, exclude: set[str] | None = None
    ) -> None:
        self.send_seq += 1
        await self.socket.send_text(
            Envelope(
                protocol_version=VERSION,
                msg_type=kind,
                robot_id=self.robot_id,
                session_id=self.session.session_id if self.session else None,
                seq=self.send_seq,
                sent_at=datetime.now(UTC),
                payload=payload.model_dump(
                    mode="json", exclude_none=True, exclude=exclude
                ),
            ).model_dump_json()
        )

    async def send_error(self, error: LinkError) -> None:
        await self.send(
            MessageType.ERROR,
            ProtocolError(
                code=error.code, message=str(error), expected_seq=error.expected_seq
            ),
        )

    def check_sequence(self, message: Envelope) -> None:
        if message.seq < self.expected_seq:
            raise LinkError("DUPLICATE_SEQ", "Sequence already used", self.expected_seq)
        if message.seq > self.expected_seq:
            if self.session:
                self.session.quality.sequence_gaps += message.seq - self.expected_seq
            raise LinkError("SEQUENCE_GAP", "Sequence skipped", self.expected_seq)

    async def handshake(self) -> RobotSession:
        message = await self.receive()
        self.robot_id = message.robot_id
        if (
            message.msg_type != MessageType.HELLO
            or message.robot_id is None
            or message.session_id is not None
        ):
            raise LinkError(
                "EXPECTED_HELLO", "Send HELLO with robot_id and null session_id"
            )
        self.check_sequence(message)
        token = message.payload.get("token")
        if not (
            settings.robot_dev_token
            and isinstance(token, str)
            and hmac.compare_digest(
                token.encode(errors="surrogatepass"), settings.robot_dev_token.encode()
            )
        ):
            raise LinkError("AUTH_FAILED", "Invalid or missing development token")
        hello = Hello.model_validate(message.payload)
        if hello.resume_session_id is not None:
            previous = registry.robots.get(message.robot_id)
            if previous is None or previous.session_id != hello.resume_session_id:
                raise LinkError("SESSION_EXPIRED", "Resume session no longer exists")
            if hello.last_ack_seq > previous.last_sample_seq:
                raise LinkError(
                    "INVALID_RESUME", "Acknowledgement exceeds server state"
                )
        session = registry.connect(
            message.robot_id, hello.capabilities, hello.resume_session_id
        )
        if session is None:
            raise LinkError("ROBOT_ALREADY_CONNECTED", "Robot has an active session")
        self.session = session
        self.session_generation = session.connection_generation
        session.platform = hello.platform
        if "commands-v1" in hello.capabilities:
            snapshot = StateSnapshot.model_validate(hello.snapshot)
            if hello.platform == "rover" and snapshot.pose is None:
                raise LinkError("INVALID_SNAPSHOT", "Rover snapshots require a pose")
            try:
                await to_thread(
                    commands.store.reconcile,
                    session.robot_id,
                    snapshot.model_dump(mode="json"),
                )
            except SQLAlchemyError as exc:
                raise LinkError(
                    "DATABASE_UNAVAILABLE", "Command storage unavailable"
                ) from exc
            except Conflict as exc:
                raise LinkError(exc.code, str(exc)) from exc
            session.executing_command_id = snapshot.executing_command_id
        self.expected_seq += 1
        await self.send(
            MessageType.WELCOME,
            Welcome(
                session_id=session.session_id,
                server_time=datetime.now(UTC),
                report_depth=True if "buffer-depth-v1" in hello.capabilities else None,
                resumed=hello.resume_session_id is not None,
                last_ack_seq=session.last_sample_seq,
            ),
            exclude=(
                {"resumed", "last_ack_seq"}
                if "resilience-v1" not in session.capabilities
                else None
            ),
        )
        metrics.handshakes.labels("resumed" if hello.resume_session_id else "new").inc()
        return session

    async def validated(self, session: RobotSession) -> tuple[Envelope, BaseModel]:
        message = await self.receive()
        if (
            message.robot_id != session.robot_id
            or message.session_id != session.session_id
        ):
            raise LinkError(
                "SESSION_MISMATCH", "Use the negotiated robot and session IDs"
            )
        self.check_sequence(message)
        model = ROBOT_PAYLOADS.get(message.msg_type)
        if model is None:
            raise LinkError(
                "UNEXPECTED_MESSAGE_TYPE", "Message is not accepted from robots"
            )
        payload = model.model_validate(message.payload)
        self.expected_seq += 1
        session.last_seen = datetime.now(UTC)
        metrics.messages.labels(message.msg_type.value).inc()
        session.quality.received_frames += 1
        if message.msg_type == MessageType.HEARTBEAT:
            session.quality.heartbeat(time.monotonic())
            await self.send(
                MessageType.HEARTBEAT_ACK,
                HeartbeatAck(
                    ack_seq=message.seq,
                    server_time=(
                        datetime.now(UTC)
                        if "commands-v1" in session.capabilities
                        else None
                    ),
                    lease_expires_at=self.lease_end,
                    lease_id=UUID(self.lease_id) if self.lease_id else None,
                ),
            )
        if isinstance(payload, HeartbeatAck):
            sent = self.pending_heartbeats.pop(payload.ack_seq, None)
            if sent is not None:
                session.quality.heartbeat(time.monotonic())
                latency = time.perf_counter() - sent
                metrics.rtt.observe(latency)
                session.quality.observe_rtt(latency * 1000)
        return message, payload

    async def read_ahead(self, session: RobotSession) -> None:
        # Keep heartbeat replies ahead of SQL waits. Validation and sequence
        # checks remain in wire order. Only the writer may confirm persistence.
        while True:
            try:
                item = await self.validated(session)
            except (ValidationError, LinkError) as exc:
                await self.inbox.put(exc)
            except (WebSocketDisconnect, RuntimeError, OSError) as exc:
                await self.inbox.put(exc)
                return
            else:
                await self.inbox.put(item)

    async def process(self, session: RobotSession) -> None:
        async with timeout(0.25):
            if self.reader is None:
                message, payload = await self.validated(session)
            else:
                item = await self.inbox.get()
                if isinstance(item, Exception):
                    raise item
                message, payload = item
        if isinstance(payload, Telemetry):
            if settings.fleet_store_enabled:
                await self.persist(session, payload, message.sent_at)
            # Only committed sequences can be acknowledged on reconnect.
            session.accept_telemetry(payload, message.sent_at)
            if payload.sample_seq is not None:
                await self.send(
                    MessageType.TELEMETRY_ACK,
                    TelemetryAck(sample_seq=session.last_sample_seq),
                )
        if isinstance(payload, CommandAck):
            sent = self.pending_commands.pop(payload.command_id, None)
            if sent is not None:
                session.command_rtt_ms.append((time.perf_counter() - sent) * 1000)
                del session.command_rtt_ms[:-500]
            if (
                "commands-v1" in session.capabilities
                and payload.command_id not in self.pending_commands
                and not settings.lab_probes
            ):
                if isinstance(payload, CommandResult):
                    await to_thread(
                        commands.store.feedback,
                        session.robot_id,
                        payload.command_id,
                        OUTCOMES[payload.status],
                        payload.reason,
                        payload.status,
                    )
                    if session.executing_command_id == payload.command_id:
                        session.executing_command_id = None
                else:
                    await to_thread(
                        commands.store.feedback,
                        session.robot_id,
                        payload.command_id,
                        payload.state or "ACKED",
                    )
                    if payload.state == "EXECUTING":
                        session.executing_command_id = payload.command_id
        if isinstance(payload, RobotEvent):
            session.latest_event = payload
            if settings.fleet_store_enabled:
                from app.services.missions import store as mission_store

                await to_thread(mission_store.ingest, session, payload, message.sent_at)
        if message.msg_type == MessageType.HEARTBEAT and settings.fleet_store_enabled:
            await self.persist(session)

    async def persist(
        self,
        session: RobotSession,
        payload: Telemetry | None = None,
        stamp: datetime | None = None,
    ) -> None:
        if settings.batch_ingest and database.engine.dialect.name == "postgresql":
            await self.socket.app.state.writer.persist(session, payload, stamp)
        else:
            pending = copy(session)
            if payload and stamp:
                pending.accept_telemetry(payload, stamp)
            await to_thread(missions.store.ingest, pending, payload, stamp)

    async def dispatch(self, session: RobotSession) -> None:
        deliveries, self.lease_end, self.lease_id = await to_thread(
            commands.store.dispatch, session.robot_id, active_operators
        )
        if self.lease_end is None or self.lease_end <= datetime.now(UTC):
            session.executing_command_id = None
            if not self.safety_sent:
                await self.send(
                    MessageType.SAFETY,
                    SafetyStatus(mode="SAFE_HOLD", reason="LEASE_EXPIRED"),
                )
                self.safety_sent = True
        else:
            self.safety_sent = False
        for command in deliveries:
            await self.send(MessageType.COMMAND, command)


@router.websocket("/v1/link", name="robot_link_v1")
async def robot_link(socket: WebSocket) -> None:
    await socket.accept()
    link = Link(socket)
    identity = str(uuid4())
    correlation.set(identity)
    context = {"connection_id": identity, "robot_id": None}
    try:
        try:
            async with timeout(5):
                session = await link.handshake()
        except (LinkError, TimeoutError, ValidationError) as exc:
            if isinstance(exc, TimeoutError):
                exc = LinkError("HANDSHAKE_TIMEOUT", "Send HELLO within five seconds")
            if isinstance(exc, ValidationError):
                exc = LinkError("INVALID_PAYLOAD", "Invalid HELLO payload")
            await link.send_error(exc)
            await socket.close(1009 if exc.code == "MESSAGE_TOO_LARGE" else 1008)
            return
        context["robot_id"] = session.robot_id
        logger.info("Robot connected", extra=context)
        if (
            settings.heartbeat_read_ahead
            and "commands-v1" in session.capabilities
            and not settings.lab_probes
        ):
            link.reader = asyncio.create_task(link.read_ahead(session))
        while True:
            try:
                if (
                    "commands-v1" in session.capabilities
                    and time.monotonic() >= link.next_dispatch
                    and not settings.lab_probes
                ):
                    link.next_dispatch = time.monotonic() + 0.1
                    await link.dispatch(session)
                if time.monotonic() - session.quality.last_heartbeat >= OFFLINE_SECONDS:
                    session.connected = False
                    await socket.close(1013, "Heartbeat timeout")
                    return
                if (
                    "resilience-v1" in session.capabilities
                    and time.monotonic() >= link.next_heartbeat
                ):
                    link.next_heartbeat = time.monotonic() + 1
                    link.pending_heartbeats[link.send_seq + 1] = time.perf_counter()
                    async with timeout(0.25):
                        await link.send(MessageType.HEARTBEAT, ProtocolModel())
                        if settings.lab_probes:
                            command_id = uuid4()
                            link.pending_commands[command_id] = time.perf_counter()
                            await link.send(
                                MessageType.COMMAND,
                                Command(command_id=command_id, command="STOP"),
                            )
                            link.pending_commands = {
                                key: sent
                                for key, sent in link.pending_commands.items()
                                if time.perf_counter() - sent < OFFLINE_SECONDS
                            }
                    for sent_at in link.pending_heartbeats.values():
                        if time.perf_counter() - sent_at >= OFFLINE_SECONDS:
                            session.quality.probe_misses.append(1)
                    link.pending_heartbeats = {
                        seq: sent
                        for seq, sent in link.pending_heartbeats.items()
                        if time.perf_counter() - sent < OFFLINE_SECONDS
                    }
                await link.process(session)
            except TimeoutError:
                continue
            except ValidationError:
                await link.send_error(
                    LinkError("INVALID_PAYLOAD", "Invalid message payload")
                )
            except Conflict as exc:
                await link.send_error(LinkError(exc.code, str(exc)))
            except SQLAlchemyError:
                await link.send(
                    MessageType.SAFETY,
                    SafetyStatus(
                        mode="SAFE_HOLD", reason="COMMAND_STORAGE_UNAVAILABLE"
                    ),
                )
                await socket.close(1013, "Command storage unavailable")
                return
            except LinkError as exc:
                await link.send_error(exc)
                if exc.code == "MESSAGE_TOO_LARGE":
                    await socket.close(1009)
                    return
    except WebSocketDisconnect:
        pass
    finally:
        if link.reader is not None:
            link.reader.cancel()
            await asyncio.gather(link.reader, return_exceptions=True)
        if (
            link.session is not None
            and link.session.connection_generation == link.session_generation
        ):
            link.session.connected = False
            link.session.executing_command_id = None
            if "commands-v1" in link.session.capabilities and not settings.lab_probes:
                try:
                    await to_thread(commands.store.disconnected, link.session.robot_id)
                except SQLAlchemyError:
                    pass
            logger.info("Robot disconnected", extra=context)
