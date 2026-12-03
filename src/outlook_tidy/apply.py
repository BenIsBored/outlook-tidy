"""Work out which messages move where, then (only when asked) move them. Also undo."""

import csv
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .models import Message
from .plan import PlanRow, match
from .runlog import RunLog, read_log


@dataclass
class Proposal:
    moves: dict[str, list[Message]] = field(default_factory=lambda: defaultdict(list))
    skipped_recent: Counter = field(default_factory=Counter)
    skipped_flagged: Counter = field(default_factory=Counter)
    kept: int = 0
    unmatched: list[Message] = field(default_factory=list)
    total: int = 0

    @property
    def move_count(self) -> int:
        return sum(len(v) for v in self.moves.values())


def propose(
    messages: list[Message],
    rows: list[PlanRow],
    keep_days: int,
    now: datetime | None = None,
    overrides: dict[str, PlanRow] | None = None,
) -> Proposal:
    cutoff = (now or datetime.now(UTC)) - timedelta(days=keep_days)
    proposal = Proposal(total=len(messages))
    for message in messages:
        row = match(rows, message, overrides)
        if row is None:
            proposal.unmatched.append(message)
        elif row.action == "keep":
            proposal.kept += 1
        elif message.flagged:
            proposal.skipped_flagged[row.destination] += 1
        elif message.received >= cutoff:
            proposal.skipped_recent[row.destination] += 1
        else:
            proposal.moves[row.destination].append(message)
    return proposal


def print_proposal(proposal: Proposal, keep_days: int) -> None:
    destinations = sorted(
        set(proposal.moves)
        | set(proposal.skipped_recent)
        | set(proposal.skipped_flagged),
        key=lambda d: -len(proposal.moves.get(d, [])),
    )
    print(f"\n{'Destination':<28}{'Move':>8}{'Recent':>8}{'Flagged':>9}")
    print("-" * 53)
    for dest in destinations:
        print(
            f"{dest:<28}{len(proposal.moves.get(dest, [])):>8}"
            f"{proposal.skipped_recent[dest]:>8}{proposal.skipped_flagged[dest]:>9}"
        )
    print("-" * 53)
    stays = proposal.total - proposal.move_count
    print(
        f"Inbox now: {proposal.total}   to move: {proposal.move_count}   stays in inbox: {stays}"
    )
    print(
        f"  (stays = kept by plan {proposal.kept}, newer than {keep_days} days "
        f"{sum(proposal.skipped_recent.values())}, flagged {sum(proposal.skipped_flagged.values())}, "
        f"not in plan {len(proposal.unmatched)})"
    )
    if proposal.unmatched:
        top = Counter(m.sender for m in proposal.unmatched).most_common(10)
        print("\nBiggest senders not in the plan:")
        for sender, count in top:
            print(f"  {count:>5}  {sender}")


def write_preview(proposal: Proposal, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["destination", "sender", "subject", "received"])
        for dest, messages in sorted(proposal.moves.items()):
            for m in messages:
                writer.writerow(
                    [dest, m.sender, m.subject, m.received.date().isoformat()]
                )


def resolve_folders(
    client, names: set[str], log: RunLog, create: bool
) -> dict[str, str]:
    """Map destination names to folder ids, creating missing folders if allowed."""
    existing = {name.lower(): fid for name, fid in client.folders().items()}
    ids: dict[str, str] = {}
    for name in sorted(names):
        if name == "Archive":
            ids[name] = client.well_known_folder_id("archive")
        elif name.lower() in existing:
            ids[name] = existing[name.lower()]
        elif create:
            ids[name] = client.create_folder(name)
            log.write("folder_created", folder=name, folder_id=ids[name])
            print(f"Created folder: {name}")
        else:
            ids[name] = ""
    return ids


def execute(client, proposal: Proposal, log: RunLog) -> tuple[int, int]:
    inbox_id = client.well_known_folder_id("inbox")
    folder_ids = resolve_folders(client, set(proposal.moves), log, create=True)
    moved = failed = 0
    for dest, messages in proposal.moves.items():
        by_id = {m.id: m for m in messages}
        print(f"Moving {len(messages)} to {dest}...", flush=True)
        for result in client.move_messages(list(by_id), folder_ids[dest]):
            m = by_id[result.old_id]
            base = {
                "message_id": result.old_id,
                "sender": m.sender,
                "subject": m.subject,
                "to_folder": dest,
            }
            if result.error:
                failed += 1
                log.write("move_failed", **base, error=result.error)
            else:
                moved += 1
                log.write(
                    "move",
                    **base,
                    new_id=result.new_id,
                    from_folder_id=inbox_id,
                    to_folder_id=folder_ids[dest],
                )
    log.write("finish", moved=moved, failed=failed)
    return moved, failed


def undo(client, log_path: Path, log: RunLog) -> tuple[int, int]:
    back: dict[str, list[str]] = defaultdict(list)
    for record in read_log(log_path):
        if record.get("event") == "move":
            back[record["from_folder_id"]].append(record["new_id"])
    moved = failed = 0
    for folder_id, ids in back.items():
        for result in client.move_messages(ids, folder_id):
            if result.error:
                failed += 1
                log.write("undo_failed", message_id=result.old_id, error=result.error)
            else:
                moved += 1
                log.write(
                    "undo_move",
                    message_id=result.old_id,
                    new_id=result.new_id,
                    to_folder_id=folder_id,
                )
    log.write("finish", moved=moved, failed=failed)
    return moved, failed


def count_undoable(log_path: Path) -> int:
    return sum(1 for r in read_log(log_path) if r.get("event") == "move")
