"""REST-роутер сообщений: /messages (GET, POST, DELETE)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.ws_hub import hub
from app.db.base import get_session
from app.db.models import User
from app.models.schemas import MessageIn, MessageOut, WSEventOut
from app.services import message_service

router = APIRouter(prefix="/messages", tags=["messages"])


@router.get("", response_model=list[MessageOut])
async def get_history(
    peer_id: int = Query(..., description="ID собеседника"),
    limit: int = Query(100, ge=1, le=500),
    before_id: int | None = Query(None, description="Постраничная загрузка: ID сообщения, ранее которого искать"),
    current: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> list[MessageOut]:
    """История переписки с конкретным пользователем."""
    return await message_service.get_conversation(db, current.id, peer_id, limit, before_id)


@router.post("", response_model=MessageOut, status_code=status.HTTP_201_CREATED)
async def post_message(
    payload: MessageIn,
    current: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> MessageOut:
    """Отправить сообщение (опционально — с прикреплённым файлом)."""
    if payload.recipient_id == current.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Нельзя отправить сообщение самому себе")
    msg_out = await message_service.send_message(db, current.id, payload)
    envelope = WSEventOut(type="message", data=msg_out.model_dump(mode="json")).model_dump(mode="json")
    await hub.send_to_user(msg_out.recipient_id, envelope)
    await hub.send_to_user(msg_out.sender_id, envelope)
    return msg_out


@router.delete(
    "/{message_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_model=None,
    response_class=Response,
)
async def delete_message(
    message_id: int,
    current: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> Response:
    """Мягкое удаление сообщения автором."""
    ok = await message_service.soft_delete(db, message_id, current.id)
    if not ok:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Сообщение не найдено или недоступно")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
