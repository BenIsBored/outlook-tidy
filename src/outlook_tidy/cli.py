"""Command line entry point: outlook-tidy [--demo] <command>."""

import csv
import shutil
from pathlib import Path
from typing import Annotated

import typer

from . import analyse as analyse_mod
from .apply import (
    count_undoable,
    execute,
    print_proposal,
    propose,
    resolve_folders,
    write_preview,
)
from .apply import undo as undo_moves
from .config import PROJECT_ROOT, Settings
from .graph import GraphError
from .plan import PlanError, load_overrides, load_plan
from .rules import build_rule, group_rules, rule_name, wanted_rules
from .runlog import RunLog
from .unsubscribe import build_page

app = typer.Typer(add_completion=False, no_args_is_help=True, help=__doc__)
state: dict = {"settings": Settings()}

KeepDays = Annotated[
    int, typer.Option(help="Never move mail newer than this many days.")
]


@app.callback()
def main(
    demo: Annotated[
        bool, typer.Option("--demo", help="Use a made-up mailbox. No sign-in needed.")
    ] = False,
):
    state["settings"] = Settings(demo=demo)


def _settings() -> Settings:
    return state["settings"]


def _client():
    settings = _settings()
    if settings.demo:
        from .fake import FakeClient

        return FakeClient()
    from .auth import get_token
    from .graph import GraphClient

    return GraphClient(get_token(settings, interactive=False))


def _confirm(phrase: str) -> None:
    typed = typer.prompt(
        f'Type "{phrase}" to go ahead (anything else cancels)',
        default="",
        show_default=False,
    )
    if typed.strip() != phrase:
        print("Cancelled. Nothing was changed.")
        raise typer.Exit(1)


def _plan_path() -> Path:
    settings = _settings()
    path = settings.data_dir / "plan.csv"
    if settings.demo and not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(PROJECT_ROOT / "examples" / "plan.demo.csv", path)
    return path


def _run(fn):
    """Turn expected failures into readable messages instead of tracebacks."""
    try:
        return fn()
    except (GraphError, PlanError) as exc:
        print(f"Error: {exc}")
        raise typer.Exit(2)


@app.command()
def auth():
    """Sign in with your Microsoft account (device code) and cache the token."""
    settings = _settings()
    if settings.demo:
        print("Demo mode doesn't need a sign-in.")
        return
    from .auth import get_token

    get_token(settings, interactive=True)
    print("Signed in. Token cached in .cache/token.json")


@app.command()
def analyse(keep_days: KeepDays = 30):
    """Read-only: summarise the inbox by sender into data/*.csv."""

    def go():
        settings = _settings()
        log = RunLog(settings.log_dir, "analyse", demo=settings.demo)
        print("Reading inbox (read-only)...", flush=True)
        messages = list(_client().inbox_messages())
        stats = analyse_mod.run_analysis(messages, settings.data_dir, keep_days)
        log.write("finish", **stats)
        print(
            f"{stats['messages']} messages from {stats['senders']} senders ({stats['domains']} domains), "
            f"{stats['unread']} unread, {stats['with_unsubscribe']} senders with an unsubscribe link."
        )
        print(f"Wrote messages.csv, senders.csv and domains.csv to {settings.data_dir}")

    _run(go)


@app.command()
def survey():
    """Read-only: list every user folder (Inbox subfolders included) and who sends to each."""

    def go():
        from .survey import run_survey, skip_ids

        settings = _settings()
        log = RunLog(settings.log_dir, "survey", demo=settings.demo)
        client = _client()
        if settings.demo:
            client.place_demo_tree()
        print("Reading folders (read-only)...", flush=True)
        folders = client.folder_tree(skip_ids(client))
        messages = {}
        for folder in folders:
            print(f"  {folder.path} ({folder.total})", flush=True)
            messages[folder.id] = list(client.folder_messages(folder.id))
        stats = run_survey(folders, messages, settings.data_dir)
        log.write("finish", **stats)
        print(
            f"{stats['folders']} folders ({stats['empty_folders']} empty), {stats['messages']} messages."
        )
        print(
            f"Wrote folders.csv, folder-senders.csv and folder-messages.csv to {settings.data_dir}"
        )

    _run(go)


@app.command()
def migrate(
    really: Annotated[
        bool,
        typer.Option(
            "--apply", help="Actually move mail. Without this it's a dry run."
        ),
    ] = False,
):
    """Merge folders per data/mapping.csv (from,to). Dry run unless --apply."""

    def go():
        from . import migrate as mig
        from .survey import skip_ids

        settings = _settings()
        mapping = mig.load_mapping(settings.data_dir / "mapping.csv")
        client = _client()
        if settings.demo:
            client.place_demo_tree()
        folders = client.folder_tree(skip_ids(client))
        migration = mig.plan_migration(client, mapping, folders)
        mig.print_migration(migration)
        preview = settings.data_dir / "migrate-preview.csv"
        mig.write_preview(migration, preview)
        print(f"\nEvery proposed move is listed in {preview}")
        if not really:
            print("Dry run: nothing was changed. Re-run with --apply to move mail.")
            return
        if migration.move_count == 0:
            print("Nothing to move.")
            return
        _confirm(f"MOVE {migration.move_count}")
        log = RunLog(
            settings.log_dir,
            "migrate",
            demo=settings.demo,
            planned=migration.move_count,
        )
        moved, failed = mig.execute(client, migration, folders, log)
        print(f"\nMoved {moved}, failed {failed}. Log: {log.path}")
        print(
            f"To reverse this run: outlook-tidy undo {log.path.relative_to(PROJECT_ROOT)}"
        )

    _run(go)


@app.command(name="mark-read")
def mark_read(
    log_file: Annotated[Path, typer.Argument(help="A migrate log from logs/.")],
):
    """Mark read every email a migrate run moved that was unread."""

    def go():
        from .migrate import unread_from_log
        from .runlog import read_log

        settings = _settings()
        path = log_file if log_file.is_absolute() else PROJECT_ROOT / log_file
        ids = unread_from_log(read_log(path))
        print(f"{len(ids)} moved emails were unread.")
        if not ids:
            return
        _confirm(f"READ {len(ids)}")
        log = RunLog(
            settings.log_dir, "mark-read", demo=settings.demo, source=path.name
        )
        done = failed = 0
        for result in _client().mark_read(ids):
            if result.error:
                failed += 1
                log.write(
                    "mark_read_failed", message_id=result.old_id, error=result.error
                )
            else:
                done += 1
                log.write("marked_read", message_id=result.old_id)
        log.write("finish", marked=done, failed=failed)
        print(f"Marked {done} read, failed {failed}. Log: {log.path}")

    _run(go)


@app.command(name="remove-empty")
def remove_empty(
    really: Annotated[
        bool, typer.Option("--apply", help="Actually remove folders.")
    ] = False,
):
    """Remove folders that mapping.csv moved away (or marks "(remove, empty)") once they hold no mail."""

    def go():
        from . import migrate as mig
        from .survey import skip_ids

        settings = _settings()
        path = settings.data_dir / "mapping.csv"
        with path.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        sources = [
            r["from"]
            for r in rows
            if (r["to"] or "").strip()
            and not r["to"].startswith("(leave")
            and r["to"].strip().lower() != r["from"].strip().lower()
        ]
        client = _client()
        folders = client.folder_tree(skip_ids(client))
        targets = mig.removable_folders(sources, folders)
        for folder in targets:
            print(f"  empty: {folder.path}")
        print(f"{len(targets)} empty folders can be removed.")
        if not targets or not really:
            if targets:
                print("Dry run: nothing removed. Re-run with --apply.")
            return
        _confirm(f"REMOVE {len(targets)}")
        log = RunLog(settings.log_dir, "remove-empty", demo=settings.demo)
        for folder in targets:
            client.delete_folder(folder.id)
            log.write("folder_removed", folder=folder.path, folder_id=folder.id)
        log.write("finish", removed=len(targets))
        print(f"Removed {len(targets)}. Log: {log.path}")

    _run(go)


@app.command()
def apply(
    keep_days: KeepDays = 30,
    really: Annotated[
        bool,
        typer.Option(
            "--apply", help="Actually move mail. Without this it's a dry run."
        ),
    ] = False,
    only: Annotated[
        str,
        typer.Option(
            help="Only touch mail whose sender contains this text, e.g. a test sender."
        ),
    ] = "",
):
    """Move inbox mail according to data/plan.csv. Dry run unless --apply."""

    def go():
        settings = _settings()
        rows = load_plan(_plan_path())
        overrides = load_overrides(settings.data_dir / "overrides.csv")
        if overrides:
            print(f"Using {len(overrides)} per-message overrides from overrides.csv")
        client = _client()
        messages = list(client.inbox_messages())
        if only:
            messages = [m for m in messages if only.lower() in m.sender]
            print(f"--only {only}: {len(messages)} matching messages")
        proposal = propose(messages, rows, keep_days, overrides=overrides)
        print_proposal(proposal, keep_days)
        preview = settings.data_dir / "dry-run.csv"
        write_preview(proposal, preview)
        print(f"\nEvery proposed move is listed in {preview}")
        if not really:
            print("Dry run: nothing was changed. Re-run with --apply to move mail.")
            return
        if proposal.move_count == 0:
            print("Nothing to move.")
            return
        _confirm(f"MOVE {proposal.move_count}")
        log = RunLog(
            settings.log_dir,
            "apply",
            demo=settings.demo,
            keep_days=keep_days,
            planned=proposal.move_count,
        )
        moved, failed = execute(client, proposal, log)
        print(f"\nMoved {moved}, failed {failed}. Log: {log.path}")
        print(
            f"To reverse this run: outlook-tidy undo {log.path.relative_to(PROJECT_ROOT)}"
        )

    _run(go)


@app.command()
def rules(
    really: Annotated[
        bool, typer.Option("--apply", help="Actually create rules.")
    ] = False,
):
    """Create Outlook inbox rules for plan rows marked rule=y. Dry run unless --apply."""

    def go():
        settings = _settings()
        groups = group_rules(wanted_rules(load_plan(_plan_path())))
        client = _client()
        existing = client.rules()
        existing_names = {r.get("displayName") for r in existing}
        todo = [g for g in groups if rule_name(g) not in existing_names]
        print(
            f"{len(groups)} rules in the plan, {len(groups) - len(todo)} already exist, {len(todo)} to create."
        )
        for group in todo:
            senders = ", ".join(group.senders())
            subject = (
                f" [subject: {' | '.join(group.subject_terms)}]"
                if group.subject_terms
                else ""
            )
            print(
                f"  -> {group.destination}: {senders[:90]}{'...' if len(senders) > 90 else ''}{subject}"
            )
        if not todo:
            return
        if not really:
            print("Dry run: no rules were created. Re-run with --apply.")
            return
        _confirm(f"CREATE {len(todo)}")
        log = RunLog(settings.log_dir, "rules", demo=settings.demo)
        folder_ids = resolve_folders(
            client, {g.destination for g in todo}, log, create=True
        )
        sequence = max((r.get("sequence", 0) for r in existing), default=0) + 1
        created = 0
        for group in todo:
            rule = build_rule(group, folder_ids[group.destination], sequence)
            try:
                client.create_rule(rule)
            except GraphError as exc:
                log.write("rule_failed", rule=rule["displayName"], error=str(exc))
                print(f"  Failed: {rule['displayName']}: {exc}")
                continue
            log.write(
                "rule_created",
                rule=rule["displayName"],
                conditions=rule["conditions"],
                folder=group.destination,
            )
            created += 1
            sequence += 1
        log.write("finish", created=created)
        print(f"Created {created} rules. Log: {log.path}")

    _run(go)


@app.command()
def undo(log_file: Annotated[Path, typer.Argument(help="An apply log from logs/.")]):
    """Move everything from an apply run back to where it came from."""

    def go():
        settings = _settings()
        path = log_file if log_file.is_absolute() else PROJECT_ROOT / log_file
        if not path.exists():
            raise PlanError(f"Log not found: {path}")
        count = count_undoable(path)
        print(f"{count} moves in {path.name} can be reversed.")
        if count == 0:
            return
        _confirm(f"UNDO {count}")
        log = RunLog(settings.log_dir, "undo", demo=settings.demo, source=path.name)
        moved, failed = undo_moves(_client(), path, log)
        print(f"Moved back {moved}, failed {failed}. Log: {log.path}")

    _run(go)


@app.command()
def unsubscribe():
    """Build data/unsubscribe.html from senders.csv (run analyse first)."""

    def go():
        settings = _settings()
        senders_csv = settings.data_dir / "senders.csv"
        if not senders_csv.exists():
            raise PlanError("No senders.csv yet. Run `analyse` first.")
        with senders_csv.open(newline="", encoding="utf-8") as handle:
            senders = list(csv.DictReader(handle))
        out = settings.data_dir / "unsubscribe.html"
        count = build_page(senders, out)
        print(f"Listed {count} senders in {out}")

    _run(go)


if __name__ == "__main__":
    app()
