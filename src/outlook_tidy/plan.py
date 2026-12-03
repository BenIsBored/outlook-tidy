"""Read plan.csv and match messages to plan rows.

Columns:
  sender            an address (news@shop.example) or a whole domain (@shop.example,
                    which also covers subdomains such as mail.shop.example)
  subject_contains  optional; terms separated by "|", any one matching (case-insensitive)
  action            file | archive | keep
  folder            destination folder name for action=file
  rule              y to create an Outlook rule for this row
  note              free text, ignored

Rows are checked top to bottom and the first match wins, so put narrow rows
(sender + subject) above broad ones (whole domain).
"""

import csv
from dataclasses import dataclass
from pathlib import Path

from .models import Message

ACTIONS = {"file", "archive", "keep"}
COLUMNS = ["sender", "subject_contains", "action", "folder", "rule", "note"]


class PlanError(ValueError):
    pass


@dataclass
class PlanRow:
    line: int
    sender: str
    subject_terms: list[str]
    action: str
    folder: str
    rule: bool

    @property
    def is_domain(self) -> bool:
        return self.sender.startswith("@")

    @property
    def destination(self) -> str:
        return "Archive" if self.action == "archive" else self.folder

    def matches(self, message: Message) -> bool:
        if self.is_domain:
            domain = self.sender[1:]
            if not (message.domain == domain or message.domain.endswith("." + domain)):
                return False
        elif message.sender != self.sender:
            return False
        if self.subject_terms:
            subject = message.subject.lower()
            return any(term in subject for term in self.subject_terms)
        return True

    def label(self) -> str:
        if self.subject_terms:
            return f"{self.sender} [subject: {' | '.join(self.subject_terms)}]"
        return self.sender


def load_plan(path: Path) -> list[PlanRow]:
    if not path.exists():
        raise PlanError(
            f"No plan found at {path}. Run `analyse` first, then create the plan."
        )
    rows: list[PlanRow] = []
    errors: list[str] = []
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        missing = {"sender", "action"} - set(reader.fieldnames or [])
        if missing:
            raise PlanError(
                f"{path.name} is missing column(s): {', '.join(sorted(missing))}"
            )
        for line, raw in enumerate(reader, start=2):
            sender = (raw.get("sender") or "").strip().lower()
            if not sender or sender.startswith("#"):
                continue
            action = (raw.get("action") or "").strip().lower()
            folder = (raw.get("folder") or "").strip()
            terms = [
                t.strip().lower()
                for t in (raw.get("subject_contains") or "").split("|")
                if t.strip()
            ]
            if action not in ACTIONS:
                errors.append(
                    f"line {line}: action '{action}' should be one of {', '.join(sorted(ACTIONS))}"
                )
                continue
            if action == "file" and not folder:
                errors.append(f"line {line}: action=file needs a folder")
                continue
            if "/" in folder:
                errors.append(
                    f"line {line}: nested folders ('{folder}') aren't supported, use a top-level name"
                )
                continue
            rows.append(
                PlanRow(
                    line=line,
                    sender=sender,
                    subject_terms=terms,
                    action=action,
                    folder=folder,
                    rule=(raw.get("rule") or "").strip().lower()
                    in {"y", "yes", "true", "1"},
                )
            )
    if errors:
        raise PlanError("Problems in plan.csv:\n  " + "\n  ".join(errors))
    return rows


def load_overrides(path: Path) -> dict[str, PlanRow]:
    """Optional per-message decisions (columns: id, action, folder, note) that beat plan.csv.

    Useful for senders whose mail spans topics, such as a partner forwarding
    everything from house sale paperwork to wedding quotes. No rules are made from these.
    """
    if not path.exists():
        return {}
    overrides: dict[str, PlanRow] = {}
    errors: list[str] = []
    with path.open(newline="", encoding="utf-8") as handle:
        for line, raw in enumerate(csv.DictReader(handle), start=2):
            message_id = (raw.get("id") or "").strip()
            action = (raw.get("action") or "").strip().lower()
            folder = (raw.get("folder") or "").strip()
            if not message_id:
                continue
            if action not in ACTIONS or (action == "file" and not folder):
                errors.append(
                    f"line {line}: needs action file/archive/keep (and a folder for file)"
                )
                continue
            overrides[message_id] = PlanRow(
                line, f"id:{message_id[:12]}", [], action, folder, False
            )
    if errors:
        raise PlanError(f"Problems in {path.name}:\n  " + "\n  ".join(errors))
    return overrides


def match(
    rows: list[PlanRow], message: Message, overrides: dict[str, PlanRow] | None = None
) -> PlanRow | None:
    if overrides and message.id in overrides:
        return overrides[message.id]
    for row in rows:
        if row.matches(message):
            return row
    return None
