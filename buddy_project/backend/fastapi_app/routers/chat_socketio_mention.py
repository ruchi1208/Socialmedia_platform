# backend/fastapi_app/routers/chat_socketio_mention.py
"""
Socket.IO events for Story Mention flow.
chat.py ના sio instance પર register કરવા માટે.

Usage — chat.py ના અંતે add કરો:
    from backend.fastapi_app.routers.chat_socketio_mention import register_mention_events
    register_mention_events(sio, _sid_to_user)
"""

import logging
import uuid
from datetime import datetime, timezone

log = logging.getLogger(__name__)


def register_mention_events(sio, sid_to_user: dict):
    """sio instance પર mention-related Socket.IO events register કરે."""

    # ── 1. mention_request ────────────────────────────────────────────────────
    # create_story.html submitStory() માંથી emit થાય:
    #   socket.emit('mention_request', {
    #       to_user_id, from_username, from_avatar, story_id, story_media_url
    #   })
    @sio.on("mention_request")
    async def handle_mention_request(sid, data):
        """
        Real-time: author → mentioned user ના room માં push.
        (HTTP route already saves to DB + emits new_message;
         આ handler extra push છે જો user online હોય.)
        """
        to_user_id = str(data.get("to_user_id", ""))
        if not to_user_id:
            return

        from_user_id = sid_to_user.get(sid, "")

        payload = {
            "type": "mention_request_notification",
            "from_user_id": from_user_id,
            "from_username": data.get("from_username", ""),
            "from_avatar": data.get("from_avatar", ""),
            "story_id": data.get("story_id"),
            "story_media_url": data.get("story_media_url", ""),
        }

        await sio.emit("mention_request_notification", payload, room=f"user_{to_user_id}")
        log.info("mention_request_notification sent to user_%s", to_user_id)

    # ── 2. mention_response ───────────────────────────────────────────────────
    # chat.html Accept/Decline button → socket.emit('mention_response', {...})
    @sio.on("mention_response")
    async def handle_mention_response(sid, data):
        """
        Mentioned user ના Accept/Decline → author ને real-time notification.
        (HTTP route already handles DB + new_message for accept;
         decline no chat msg, just notification.)
        """
        to_user_id = str(data.get("to_user_id", ""))   # author_id
        action     = data.get("action", "")             # 'accepted' | 'declined'
        story_id   = data.get("story_id")
        from_user_id = sid_to_user.get(sid, "")

        if not to_user_id or action not in ("accepted", "declined"):
            return

        payload = {
            "type": "mention_response_notification",
            "from_user_id": from_user_id,
            "from_username": data.get("from_username", ""),
            "from_avatar": data.get("from_avatar", ""),
            "story_id": story_id,
            "action": action,
        }

        await sio.emit(
            "mention_response_notification",
            payload,
            room=f"user_{to_user_id}",
        )
        log.info(
            "mention_response_notification action=%s story=%s → user_%s",
            action, story_id, to_user_id,
        )