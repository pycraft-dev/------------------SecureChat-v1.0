"""WebSocket /ws — обмен сообщениями и индикаторы набора/прочтения в реальном времени."""
from __future__ import annotations

import logging

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect, status
from jose import JWTError

from app.api.ws_hub import hub
from app.core.security import decode_token
from app.db.base import SessionLocal
from app.db.models import User, UserStatus
from app.models.schemas import MessageIn, WSEventIn, WSEventOut
from app.services import message_service

router = APIRouter(tags=["ws"])
_logger = logging.getLogger(__name__)


async def _authorize(token: str | None) -> int | None:
    """Декодировать access-JWT из query-параметра, вернуть user_id или None."""
    if not token:
        return None
    try:
        payload = decode_token(token)
    except JWTError:
        return None
    if payload.get("type") != "access":
        return None
    try:
        return int(payload["sub"])
    except (KeyError, ValueError):
        return None


async def _set_status(user_id: int, status_value: str) -> None:
    """Обновить пользователя в БД (presence)."""
    async with SessionLocal() as db:
        user = await db.get(User, user_id)
        if user is not None:
            user.status = status_value
            await db.commit()


async def _handle_message_event(user_id: int, payload: dict) -> None:
    """Обработать событие type=message от клиента: шифруем, сохраняем, рассылаем."""
    try:
        msg_in = MessageIn.model_validate(payload)
    except Exception as exc:
        await hub.send_to_user(user_id, WSEventOut(type="error", data={"message": str(exc)}).model_dump())
        return
    async with SessionLocal() as db:
        msg_out = await message_service.send_message(db, user_id, msg_in)
    envelope = WSEventOut(type="message", data=msg_out.model_dump(mode="json")).model_dump(mode="json")
    await hub.send_to_user(msg_out.recipient_id, envelope)
    await hub.send_to_user(msg_out.sender_id, envelope)


@router.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    token: str | None = Query(default=None, description="Access JWT"),
) -> None:
    """WebSocket для real-time сообщений. Авторизация через ?token=ACCESS_JWT."""
    user_id = await _authorize(token)
    if user_id is None:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await websocket.accept()
    await hub.connect(user_id, websocket)
    await _set_status(user_id, UserStatus.ONLINE.value)
    online_payload = WSEventOut(
        type="presence",
        data={"user_id": user_id, "status": UserStatus.ONLINE.value},
    ).model_dump()
    await websocket.send_json(online_payload)
    await hub.broadcast(online_payload, exclude_user_id=user_id)

    try:
        while True:
            raw = await websocket.receive_json()
            try:
                event = WSEventIn.model_validate(raw)
            except Exception as exc:
                await websocket.send_json(
                    WSEventOut(type="error", data={"message": f"Некорректное событие: {exc}"}).model_dump()
                )
                continue

            if event.type == "ping":
                await websocket.send_json(WSEventOut(type="pong", data={}).model_dump())
            elif event.type == "message":
                await _handle_message_event(user_id, event.data)
            elif event.type == "typing":
                recipient = int(event.data.get("recipient_id", 0) or 0)
                if recipient:
                    await hub.send_to_user(
                        recipient,
                        WSEventOut(type="typing", data={"from": user_id}).model_dump(),
                    )
            elif event.type == "read":
                recipient = int(event.data.get("peer_id", 0) or 0)
                if recipient:
                    await hub.send_to_user(
                        recipient,
                        WSEventOut(type="read", data={"from": user_id}).model_dump(),
                    )
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        _logger.warning("ws error user=%s: %s", user_id, exc)
    finally:
        await hub.disconnect(user_id, websocket)
        if not hub.is_online(user_id):
            await _set_status(user_id, UserStatus.OFFLINE.value)
            await hub.broadcast(
                WSEventOut(
                    type="presence",
                    data={"user_id": user_id, "status": UserStatus.OFFLINE.value},
                ).model_dump(),
                exclude_user_id=user_id,
            )
