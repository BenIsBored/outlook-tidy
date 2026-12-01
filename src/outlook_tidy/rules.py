"""Turn plan rows marked rule=y into Outlook inbox rules (server-side, so they run without this tool)."""

from .plan import PlanRow

RULE_PREFIX = "outlook-tidy: "


def rule_name(row: PlanRow) -> str:
    return (RULE_PREFIX + row.label())[:255]


def build_rule(row: PlanRow, folder_id: str, sequence: int) -> dict:
    conditions: dict = {}
    if row.is_domain:
        # senderContains is a substring match, so "@shop.example" would miss subdomains;
        # the bare domain catches mail.shop.example too.
        conditions["senderContains"] = [row.sender[1:]]
    else:
        conditions["fromAddresses"] = [{"emailAddress": {"address": row.sender}}]
    if row.subject_terms:
        conditions["subjectContains"] = row.subject_terms
    return {
        "displayName": rule_name(row),
        "sequence": sequence,
        "isEnabled": True,
        "conditions": conditions,
        "actions": {"moveToFolder": folder_id, "stopProcessingRules": True},
    }


def wanted_rules(rows: list[PlanRow]) -> list[PlanRow]:
    return [r for r in rows if r.rule and r.action in {"file", "archive"}]
