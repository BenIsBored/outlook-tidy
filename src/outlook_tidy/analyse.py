"""Read-only pass over the inbox: per-message and per-sender summaries as CSV."""

import csv
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .models import Message


def _write_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def sender_summary(messages: list[Message], keep_days: int = 30) -> list[dict]:
    cutoff = datetime.now(UTC) - timedelta(days=keep_days)
    groups: dict[str, list[Message]] = defaultdict(list)
    for message in messages:
        groups[message.sender].append(message)

    rows = []
    for sender, items in groups.items():
        items.sort(key=lambda m: m.received, reverse=True)
        unsubscribe = next((m.unsubscribe for m in items if m.unsubscribe), "")
        subjects = list(dict.fromkeys(m.subject for m in items))[:3]
        rows.append(
            {
                "sender": sender,
                "name": items[0].name,
                "domain": items[0].domain,
                "count": len(items),
                "unread": sum(not m.is_read for m in items),
                "flagged": sum(m.flagged for m in items),
                "recent": sum(m.received >= cutoff for m in items),
                "oldest": items[-1].received.date().isoformat(),
                "newest": items[0].received.date().isoformat(),
                "has_unsubscribe": "y" if unsubscribe else "",
                "unsubscribe": unsubscribe,
                "sample_subjects": " | ".join(subjects),
            }
        )
    rows.sort(key=lambda r: (-r["count"], r["sender"]))
    return rows


def run_analysis(messages: list[Message], data_dir: Path, keep_days: int = 30) -> dict:
    _write_csv(
        data_dir / "messages.csv",
        [
            "id",
            "sender",
            "name",
            "subject",
            "received",
            "is_read",
            "flagged",
            "preview",
            "unsubscribe",
        ],
        [
            {
                "id": m.id,
                "sender": m.sender,
                "name": m.name,
                "subject": m.subject,
                "received": m.received.isoformat(),
                "is_read": "y" if m.is_read else "",
                "flagged": "y" if m.flagged else "",
                "preview": m.preview,
                "unsubscribe": m.unsubscribe,
            }
            for m in messages
        ],
    )

    senders = sender_summary(messages, keep_days)
    _write_csv(
        data_dir / "senders.csv",
        list(senders[0].keys()) if senders else ["sender"],
        senders,
    )

    domains: dict[str, dict] = defaultdict(lambda: {"senders": 0, "count": 0})
    for row in senders:
        domains[row["domain"]]["senders"] += 1
        domains[row["domain"]]["count"] += row["count"]
    _write_csv(
        data_dir / "domains.csv",
        ["domain", "senders", "count"],
        sorted(
            ({"domain": d, **v} for d, v in domains.items()), key=lambda r: -r["count"]
        ),
    )

    return {
        "messages": len(messages),
        "senders": len(senders),
        "domains": len(domains),
        "unread": sum(not m.is_read for m in messages),
        "with_unsubscribe": sum(1 for r in senders if r["has_unsubscribe"]),
    }
