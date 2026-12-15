"""Merge one folder scheme into another, following data/mapping.csv.

mapping.csv has columns from,to (others are ignored). `from` is a folder path as
`survey` writes it, e.g. "Inbox/Finance/HMRC"; `to` is a path in the merged scheme,
e.g. "Money & Bills" or "House/83 Highburn". Rows whose `to` is empty, the same as
`from`, or starts with "(" (such as "(leave)") move nothing.
"""

import csv
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .models import Folder, Message
from .plan import PlanError
from .runlog import RunLog


@dataclass
class Migration:
    # (from path, to path) -> messages
    moves: dict[tuple[str, str], list[Message]] = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)  # mapped folders not found

    @property
    def move_count(self) -> int:
        return sum(len(v) for v in self.moves.values())


def load_mapping(path: Path) -> list[tuple[str, str]]:
    if not path.exists():
        raise PlanError(
            f"No mapping at {path}. Run `survey`, then fill in the merge_into column "
            "of folders.csv and save it as mapping.csv with columns from,to."
        )
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    if rows and not {"from", "to"} <= set(rows[0]):
        raise PlanError(f"{path.name} needs columns from,to")
    pairs = []
    for row in rows:
        src, dest = row["from"].strip(), (row["to"] or "").strip().strip("/")
        if not dest or dest.startswith("(") or dest.lower() == src.lower():
            continue
        pairs.append((src, dest))
    return pairs


def plan_migration(
    client, mapping: list[tuple[str, str]], folders: list[Folder]
) -> Migration:
    by_path = {f.path.lower(): f for f in folders}
    migration = Migration()
    for src, dest in mapping:
        folder = by_path.get(src.lower())
        if folder is None:
            migration.missing.append(src)
            continue
        migration.moves[(folder.path, dest)] = list(client.folder_messages(folder.id))
    return migration


def print_migration(migration: Migration) -> None:
    totals = Counter()
    print(f"\n{'From':<45}{'To':<30}{'Emails':>7}")
    print("-" * 82)
    for (src, dest), messages in sorted(migration.moves.items()):
        print(f"{src[:44]:<45}{dest[:29]:<30}{len(messages):>7}")
        totals[dest.split("/")[0]] += len(messages)
    print("-" * 82)
    print(f"{'Total to move':<75}{migration.move_count:>7}")
    print("\nArriving in each top-level folder:")
    for dest, count in sorted(totals.items()):
        print(f"  {dest:<30}{count:>6}")
    if migration.missing:
        print(
            f"\nIn the mapping but not found (skipped): {', '.join(migration.missing)}"
        )


def write_preview(migration: Migration, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["from", "to", "sender", "subject", "received"])
        for (src, dest), messages in sorted(migration.moves.items()):
            for m in messages:
                writer.writerow(
                    [src, dest, m.sender, m.subject, m.received.date().isoformat()]
                )


def resolve_path(client, path: str, known: dict[str, str], log: RunLog) -> str:
    """Folder id for a path like "House/83 Highburn", creating missing levels."""
    parent_id = ""
    built = ""
    for part in path.split("/"):
        built = f"{built}/{part}" if built else part
        key = built.lower()
        if key not in known:
            known[key] = (
                client.create_child_folder(parent_id, part)
                if parent_id
                else client.create_folder(part)
            )
            log.write("folder_created", folder=built, folder_id=known[key])
            print(f"Created folder: {built}")
        parent_id = known[key]
    return parent_id


def execute(
    client, migration: Migration, folders: list[Folder], log: RunLog
) -> tuple[int, int]:
    known = {f.path.lower(): f.id for f in folders}
    moved = failed = 0
    for (src, dest), messages in sorted(migration.moves.items()):
        if not messages:
            continue
        from_id = known[src.lower()]
        to_id = resolve_path(client, dest, known, log)
        by_id = {m.id: m for m in messages}
        print(f"Moving {len(messages)}: {src} -> {dest}", flush=True)
        for result in client.move_messages(list(by_id), to_id):
            m = by_id[result.old_id]
            base = {
                "message_id": result.old_id,
                "sender": m.sender,
                "from_folder": src,
                "to_folder": dest,
                "was_read": m.is_read,
            }
            if result.error:
                failed += 1
                log.write("move_failed", **base, error=result.error)
            else:
                moved += 1
                # Same shape as apply's moves, so `outlook-tidy undo` reverses this too.
                log.write(
                    "move",
                    **base,
                    new_id=result.new_id,
                    from_folder_id=from_id,
                    to_folder_id=to_id,
                )
    log.write("finish", moved=moved, failed=failed)
    return moved, failed


def unread_from_log(records: list[dict]) -> list[str]:
    """New ids of moved messages that were unread when they moved."""
    return [
        r["new_id"]
        for r in records
        if r.get("event") == "move" and r.get("was_read") is False
    ]


def removable_folders(
    mapping_sources: list[str], folders: list[Folder], extra: list[str] = ()
) -> list[Folder]:
    """Mapped-away (or listed) folders that are now completely empty, deepest first.

    A folder only qualifies if it holds no mail and every folder below it also
    qualifies, so nothing with mail in it is ever removed.
    """
    by_path = {f.path.lower(): f for f in folders}
    wanted = {p.lower() for p in [*mapping_sources, *extra]}
    out: list[Folder] = []
    for folder in sorted(folders, key=lambda f: -f.path.count("/")):
        key = folder.path.lower()
        if key not in wanted or folder.total != 0:
            continue
        below = [p for p in by_path if p.startswith(key + "/")]
        if all(p in {o.path.lower() for o in out} for p in below):
            out.append(folder)
    return out
