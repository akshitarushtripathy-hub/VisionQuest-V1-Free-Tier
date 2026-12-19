from __future__ import annotations

from collections import OrderedDict
from datetime import datetime, timezone
from uuid import uuid4


class ConversationSessions:
    """Small in-memory conversation cache, bounded for desktop use."""

    def __init__(self, max_sessions: int = 20, max_messages: int = 40) -> None:
        self.max_sessions = max_sessions
        self.max_messages = max_messages
        self._sessions: OrderedDict[str, list[dict]] = OrderedDict()

    def messages(self, session_id: str) -> list[dict]:
        messages = self._sessions.get(session_id, [])
        return [message.copy() for message in messages]

    def add(self, session_id: str, role: str, content: str) -> dict:
        self._sessions.setdefault(session_id, [])
        self._sessions.move_to_end(session_id)
        item = {
            "id": str(uuid4()),
            "role": role,
            "content": content,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        self._sessions[session_id].append(item)
        self._sessions[session_id] = self._sessions[session_id][-self.max_messages :]
        while len(self._sessions) > self.max_sessions:
            self._sessions.popitem(last=False)
        return item.copy()

    def contains(self, session_id: str) -> bool:
        return session_id in self._sessions


conversation_sessions = ConversationSessions()
