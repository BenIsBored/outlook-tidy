"""Append-only JSONL log per run, so every change can be audited and undone."""

import json
from datetime import UTC, datetime
from pathlib import Path


class RunLog:
    def __init__(self, log_dir: Path, command: str, **context):
        log_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        self.path = log_dir / f"{stamp}-{command}.jsonl"
        self.write("start", command=command, **context)

    def write(self, event: str, **fields) -> None:
        record = {
            "ts": datetime.now(UTC).isoformat(timespec="seconds"),
            "event": event,
            **fields,
        }
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def read_log(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]
