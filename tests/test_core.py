"""Tests for plan matching, the dry-run proposal, moves/undo and rule building, all on fake data."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from outlook_tidy.apply import execute, propose, undo
from outlook_tidy.fake import FakeClient
from outlook_tidy.models import Message, best_unsubscribe_link
from outlook_tidy.plan import PlanError, load_plan, match
from outlook_tidy.rules import build_rule, group_rules
from outlook_tidy.runlog import RunLog

NOW = datetime(2026, 12, 1, tzinfo=UTC)


def msg(mid, sender, subject="Hello", days_ago=100, flagged=False):
    return Message(
        mid, sender, "", subject, NOW - timedelta(days=days_ago), True, flagged, "", ""
    )


def write_plan(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "plan.csv"
    path.write_text("sender,subject_contains,action,folder,rule,note\n" + body)
    return path


def test_unsubscribe_prefers_https():
    header = "<mailto:u@shop.example>, <https://shop.example/u?x=1>"
    assert best_unsubscribe_link(header) == "https://shop.example/u?x=1"
    assert best_unsubscribe_link("<mailto:u@shop.example>") == "mailto:u@shop.example"
    assert best_unsubscribe_link("") == ""


def test_first_match_wins_and_domain_covers_subdomains(tmp_path):
    rows = load_plan(
        write_plan(
            tmp_path,
            "@shop.example,dispatched|refund,file,Orders,y,\n"
            "@shop.example,,archive,,y,\n",
        )
    )
    assert (
        match(rows, msg("1", "orders@shop.example", "Your order was DISPATCHED")).folder
        == "Orders"
    )
    assert match(rows, msg("2", "deals@mail.shop.example", "Sale!")).action == "archive"
    assert match(rows, msg("3", "someone@notshop.example")) is None


def test_plan_validation(tmp_path):
    with pytest.raises(PlanError, match="needs a folder"):
        load_plan(write_plan(tmp_path, "a@b.example,,file,,,\n"))
    with pytest.raises(PlanError, match="should be one of"):
        load_plan(write_plan(tmp_path, "a@b.example,,delete,,,\n"))


def test_recent_flagged_and_keep_stay_in_inbox(tmp_path):
    rows = load_plan(
        write_plan(tmp_path, "@a.example,,file,Stuff,,\nfriend@b.example,,keep,,,\n")
    )
    messages = [
        msg("old", "x@a.example"),
        msg("new", "x@a.example", days_ago=5),
        msg("flag", "x@a.example", flagged=True),
        msg("friend", "friend@b.example"),
        msg("other", "z@c.example"),
    ]
    p = propose(messages, rows, keep_days=30, now=NOW)
    assert [m.id for m in p.moves["Stuff"]] == ["old"]
    assert p.skipped_recent["Stuff"] == 1
    assert p.skipped_flagged["Stuff"] == 1
    assert p.kept == 1
    assert [m.id for m in p.unmatched] == ["other"]


def test_execute_then_undo_round_trip(tmp_path):
    messages = [msg("1", "x@a.example"), msg("2", "y@b.example")]
    client = FakeClient(messages)
    rows = load_plan(
        write_plan(tmp_path, "@a.example,,file,Stuff,,\n@b.example,,archive,,,\n")
    )
    proposal = propose(list(client.inbox_messages()), rows, keep_days=30, now=NOW)

    log = RunLog(tmp_path / "logs", "apply")
    assert execute(client, proposal, log) == (2, 0)
    assert list(client.inbox_messages()) == []
    assert "Stuff" in client.folders()

    assert undo(client, log.path, RunLog(tmp_path / "logs", "undo")) == (2, 0)
    assert {m.id for m in client.inbox_messages()} == {"1", "2"}


def test_rule_shapes(tmp_path):
    rows = load_plan(
        write_plan(
            tmp_path,
            "@shop.example,refund,file,Orders,y,\nnews@x.example,,archive,,y,\n",
        )
    )
    groups = group_rules(rows)
    domain_rule = build_rule(groups[0], "fid", 3)
    assert domain_rule["conditions"] == {
        "senderContains": ["shop.example"],
        "subjectContains": ["refund"],
    }
    assert domain_rule["actions"] == {
        "moveToFolder": "fid",
        "stopProcessingRules": True,
    }
    address_rule = build_rule(groups[1], "arch", 4)
    assert address_rule["conditions"] == {"senderContains": ["news@x.example"]}


def test_only_neighbouring_rows_merge(tmp_path):
    rows = load_plan(
        write_plan(
            tmp_path,
            "@a.example,,archive,,y,\n@b.example,,archive,,y,\n"
            "@c.example,,file,Orders,y,\n@d.example,,archive,,y,\n",
        )
    )
    groups = group_rules(rows)
    assert [g.senders() for g in groups] == [
        ["a.example", "b.example"],
        ["c.example"],
        ["d.example"],
    ]


def test_override_beats_plan(tmp_path):
    from outlook_tidy.plan import load_overrides

    rows = load_plan(write_plan(tmp_path, "partner@mail.example,,keep,,,\n"))
    (tmp_path / "overrides.csv").write_text("id,action,folder,note\nm2,file,House,\n")
    overrides = load_overrides(tmp_path / "overrides.csv")
    messages = [
        msg("m1", "partner@mail.example"),
        msg("m2", "partner@mail.example", "Re: house sale"),
    ]
    p = propose(messages, rows, keep_days=30, now=NOW, overrides=overrides)
    assert [m.id for m in p.moves["House"]] == ["m2"]
    assert p.kept == 1


def test_survey_covers_inbox_subfolders_and_skips_system_folders(tmp_path):
    import csv

    from outlook_tidy.survey import run_survey, skip_ids

    client = FakeClient()
    client.place_demo_tree()
    skip = skip_ids(client)
    folders = client.folder_tree(skip)
    paths = {f.path for f in folders}
    assert {"Inbox", "Inbox/Running", "Inbox/Friends/Sam", "Sport & Events"} <= paths
    assert not any(p.startswith(("Archive", "Junk", "Sent")) for p in paths)

    messages = {f.id: list(client.folder_messages(f.id)) for f in folders}
    stats = run_survey(folders, messages, tmp_path)
    with (tmp_path / "folders.csv").open() as handle:
        rows = {r["path"]: r for r in csv.DictReader(handle)}
    sam = rows["Inbox/Friends/Sam"]
    assert int(sam["messages"]) > 0 and "mailbox.example" in sam["top_senders"]
    assert rows["Inbox/Friends"]["subfolders"] == "1"
    # Every message is counted exactly once, wherever it lives.
    assert stats["messages"] == len(client._messages)
