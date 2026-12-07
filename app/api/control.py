import asyncio
import hmac
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import (
    APIRouter,
    Depends,
    Header,
    HTTPException,
    WebSocket,
    WebSocketDisconnect,
)
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.core.config import settings
from app.services import commands
from app.services.commands import Conflict

router = APIRouter(tags=["operator presence"])
presence: dict[str, UUID] = {}


def active_operators() -> dict[str, str]:
    return {key: str(value) for key, value in presence.copy().items()}


def authenticate(authorization: str | None) -> str:
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:].encode(errors="surrogatepass")
        for operator, expected in settings.operator_tokens.items():
            if expected and hmac.compare_digest(token, expected.encode()):
                return operator
    raise HTTPException(
        401,
        detail={"code": "OPERATOR_AUTH_FAILED", "message": "Invalid operator token"},
    )


def operator_id(authorization: Annotated[str | None, Header()] = None) -> str:
    return authenticate(authorization)


Operator = Annotated[str, Depends(operator_id)]


def require_presence(operator: str) -> None:
    if operator not in presence:
        raise HTTPException(
            409,
            detail={
                "code": "OPERATOR_OFFLINE",
                "message": "Open the operator presence WebSocket",
            },
        )


@router.websocket("/v1/operators/presence")
async def operator_presence(socket: WebSocket) -> None:
    try:
        operator = authenticate(socket.headers.get("authorization"))
    except HTTPException:
        await socket.close(1008)
        return
    await socket.accept()
    if operator in presence:
        await socket.close(1008, "Operator already connected")
        return
    identity = uuid4()
    presence[operator] = identity
    await socket.send_json({"status": "connected", "operator_id": operator})
    try:
        while True:
            async with asyncio.timeout(10):
                await socket.receive_text()
            await socket.send_json({"status": "alive", "operator_id": operator})
    except (WebSocketDisconnect, TimeoutError):
        pass
    finally:
        if presence.get(operator) == identity:
            presence.pop(operator, None)
            try:
                await asyncio.to_thread(
                    commands.store.disconnect_operator, operator, str(identity)
                )
            except SQLAlchemyError:
                # A database outage still leaves the robot's local lease deadline active.
                pass


async def storage_call(method, *args):
    try:
        return await asyncio.to_thread(method, *args)
    except Conflict as exc:
        raise HTTPException(
            409, detail={"code": exc.code, "message": str(exc)}
        ) from exc
    except IntegrityError as exc:
        raise HTTPException(
            409,
            detail={
                "code": "REFERENCE_CONFLICT",
                "message": "Conflicting identity or reference",
            },
        ) from exc
    except SQLAlchemyError as exc:
        raise HTTPException(
            503,
            detail={
                "code": "STORAGE_UNAVAILABLE",
                "message": "Command storage is unavailable",
            },
        ) from exc
