"""Read-only survey of every user folder: what's where, and who sends it.

Feeds the merge mapping (folders.csv) when two folder schemes need combining.
"""

import csv
from collections import Counter, defaultdict
from pathlib import Path

from .graph import GraphError
from .models import Folder, Message

# Graph well-known names that are never surveyed or reorganised.
SKIP_WELL_KNOWN = [
    "archive",
    "junkemail",
    "sentitems",
    "deleteditems",
    "drafts",
    "outbox",
    "conversationhistory",
    "syncissues",
]


def skip_ids(client) -> set[str]:
    """IDs of the system folders to leave alone. Missing ones are ignored."""
    ids = set()
    for name in SKIP_WELL_KNOWN:
        try:
            ids.add(client.well_known_folder_id(name))
        except GraphError:
            pass  # a mailbox may simply not have this folder
    return ids


def _write_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def run_survey(
    folders: list[Folder],
    messages: dict[str, list[Message]],
    data_dir: Path,
    top_senders: int = 5,
) -> dict:
    """Write folders.csv, folder-senders.csv and folder-messages.csv.

    `messages` maps folder id -> the messages directly in that folder.
    """
    folder_rows = []
    sender_rows = []
    message_rows = []
    for folder in sorted(folders, key=lambda f: f.path.lower()):
        items = messages.get(folder.id, [])
        domains = Counter(m.domain or m.sender for m in items)
        dates = sorted(m.received for m in items)
        folder_rows.append(
            {
                "path": folder.path,
                "messages": len(items),
                "unread": sum(not m.is_read for m in items),
                "subfolders": folder.children,
                "oldest": dates[0].date().isoformat() if dates else "",
                "newest": dates[-1].date().isoformat() if dates else "",
                "top_senders": " | ".join(
                    f"{d} ({n})" for d, n in domains.most_common(top_senders)
                ),
                "merge_into": "",
            }
        )
        by_sender: dict[str, list[Message]] = defaultdict(list)
        for m in items:
            by_sender[m.sender].append(m)
        for sender, sent in sorted(by_sender.items(), key=lambda kv: -len(kv[1])):
            sender_rows.append(
                {
                    "path": folder.path,
                    "sender": sender,
                    "domain": sent[0].domain,
                    "count": len(sent),
                    "sample_subject": sent[0].subject,
                }
            )
        for m in items:
            message_rows.append(
                {
                    "id": m.id,
                    "path": folder.path,
                    "sender": m.sender,
                    "subject": m.subject,
                    "received": m.received.isoformat(),
                }
            )

    _write_csv(
        data_dir / "folders.csv",
        [
            "path",
            "messages",
            "unread",
            "subfolders",
            "oldest",
            "newest",
            "top_senders",
            "merge_into",
        ],
        folder_rows,
    )
    _write_csv(
        data_dir / "folder-senders.csv",
        ["path", "sender", "domain", "count", "sample_subject"],
        sender_rows,
    )
    _write_csv(
        data_dir / "folder-messages.csv",
        ["id", "path", "sender", "subject", "received"],
        message_rows,
    )
    return {
        "folders": len(folder_rows),
        "messages": len(message_rows),
        "empty_folders": sum(1 for r in folder_rows if r["messages"] == 0),
    }
