"""Turn plan rows marked rule=y into Outlook inbox rules (server-side, so they run without this tool).

Neighbouring rows with the same destination and no subject filter are merged into one rule
(one "sender contains" list), which keeps the rule count well under Outlook's limits.
Only *neighbouring* rows merge, so the plan's top-to-bottom precedence is preserved:
rules are created in plan order and each one stops further rules running.
"""

from dataclasses import dataclass

from .plan import PlanRow

RULE_PREFIX = "outlook-tidy: "
MAX_SENDERS_PER_RULE = 40


@dataclass
class RuleGroup:
    destination: str
    rows: list[PlanRow]

    @property
    def subject_terms(self) -> list[str]:
        return self.rows[0].subject_terms

    def senders(self) -> list[str]:
        # senderContains is a substring match: a bare domain also catches its subdomains,
        # and a full address matches just that address.
        return [r.sender[1:] if r.is_domain else r.sender for r in self.rows]

    def name(self) -> str:
        first = self.rows[0].label()
        extra = f" +{len(self.rows) - 1} more" if len(self.rows) > 1 else ""
        return (f"{RULE_PREFIX}{self.destination} <- {first}{extra}")[:255]


def wanted_rules(rows: list[PlanRow]) -> list[PlanRow]:
    return [r for r in rows if r.rule and r.action in {"file", "archive"}]


def group_rules(rows: list[PlanRow]) -> list[RuleGroup]:
    groups: list[RuleGroup] = []
    for row in rows:
        last = groups[-1] if groups else None
        if (
            last
            and not row.subject_terms
            and not last.subject_terms
            and last.destination == row.destination
            and len(last.rows) < MAX_SENDERS_PER_RULE
        ):
            last.rows.append(row)
        else:
            groups.append(RuleGroup(row.destination, [row]))
    return groups


def rule_name(group: RuleGroup) -> str:
    return group.name()


def build_rule(group: RuleGroup, folder_id: str, sequence: int) -> dict:
    conditions: dict = {"senderContains": group.senders()}
    if group.subject_terms:
        conditions["subjectContains"] = group.subject_terms
    return {
        "displayName": group.name(),
        "sequence": sequence,
        "isEnabled": True,
        "conditions": conditions,
        "actions": {"moveToFolder": folder_id, "stopProcessingRules": True},
    }
