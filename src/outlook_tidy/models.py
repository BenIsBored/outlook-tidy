"""The message shape the rest of the tool works with, independent of Graph's JSON."""

import re
from dataclasses import dataclass
from datetime import datetime


@dataclass
class Message:
    id: str
    sender: str  # lower-cased email address
    name: str
    subject: str
    received: datetime
    is_read: bool
    flagged: bool
    preview: str
    unsubscribe: str  # best link from the List-Unsubscribe header, or ""

    @property
    def domain(self) -> str:
        return self.sender.rsplit("@", 1)[-1] if "@" in self.sender else ""


@dataclass
class Folder:
    id: str
    path: str  # e.g. "Inbox/Finance/Pensions"
    total: int
    unread: int
    children: int


def best_unsubscribe_link(header: str) -> str:
    """Pick a link from a List-Unsubscribe header, preferring https over mailto.

    The header looks like: <mailto:unsub@example.com>, <https://example.com/u?x=1>
    """
    links = re.findall(r"<([^>]+)>", header or "")
    for link in links:
        if link.lower().startswith("https://"):
            return link
    for link in links:
        if link.lower().startswith(("http://", "mailto:")):
            return link
    return ""


def from_graph(item: dict) -> Message:
    sender = (item.get("from") or {}).get("emailAddress") or {}
    headers = {
        h["name"].lower(): h["value"] for h in item.get("internetMessageHeaders") or []
    }
    return Message(
        id=item["id"],
        sender=(sender.get("address") or "").lower(),
        name=sender.get("name") or "",
        subject=item.get("subject") or "",
        received=datetime.fromisoformat(item["receivedDateTime"]),
        is_read=bool(item.get("isRead")),
        flagged=(item.get("flag") or {}).get("flagStatus") == "flagged",
        preview=(item.get("bodyPreview") or "")
        .replace("\r", " ")
        .replace("\n", " ")[:200],
        unsubscribe=best_unsubscribe_link(headers.get("list-unsubscribe", "")),
    )
