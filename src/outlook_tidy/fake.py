"""Made-up mailbox for --demo runs, tests and screenshots. No real data, no network."""

import random
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

from .graph import MoveResult
from .models import Folder, Message

# (name, address, emails per year, read rate, has unsubscribe, subjects)
SENDERS = [
    (
        "The Weekly Brew",
        "news@weeklybrew.example",
        52,
        0.2,
        True,
        [
            "This week: cold brew season",
            "Five beans worth trying",
            "Your weekly brew is here",
        ],
    ),
    (
        "Trailhead Outdoor",
        "offers@trailhead-outdoor.example",
        90,
        0.1,
        True,
        [
            "Up to 40% off waterproofs",
            "New season boots have landed",
            "Last chance: weekend sale",
        ],
    ),
    (
        "Pixel Forge Games",
        "hello@pixelforge.example",
        40,
        0.3,
        True,
        ["Our autumn sale starts now", "Patch notes: 2.4", "Wishlist item on sale"],
    ),
    (
        "Northern Running Co",
        "team@northernrunning.example",
        30,
        0.5,
        True,
        [
            "Your race entry is confirmed",
            "Club night moves to Thursday",
            "New trail shoes in store",
        ],
    ),
    (
        "Crag & Chalk Climbing",
        "info@cragandchalk.example",
        24,
        0.6,
        True,
        [
            "New problems set this week",
            "Membership renewal reminder",
            "Bouldering league results",
        ],
    ),
    (
        "Data Digest",
        "digest@datadigest.example",
        52,
        0.15,
        True,
        ["Data Digest #212", "Data Digest #213", "Data Digest: the year in charts"],
    ),
    (
        "Shopwell",
        "deals@shopwell.example",
        120,
        0.05,
        True,
        [
            "Deals picked for you",
            "Flash sale ends tonight",
            "Back in stock: things you viewed",
        ],
    ),
    (
        "Shopwell",
        "orders@shopwell.example",
        20,
        0.95,
        False,
        [
            "Your order has been dispatched",
            "Your order has been delivered",
            "Your refund has been processed",
        ],
    ),
    (
        "Parcelpoint",
        "tracking@parcelpoint.example",
        25,
        0.9,
        False,
        ["Your parcel is on its way", "Delivered: your parcel", "We missed you today"],
    ),
    (
        "Brightside Energy",
        "billing@brightside-energy.example",
        12,
        0.9,
        False,
        [
            "Your energy bill is ready",
            "Time for a meter reading",
            "Your annual statement",
        ],
    ),
    (
        "Riverside Water",
        "accounts@riverside-water.example",
        4,
        0.9,
        False,
        ["Your water bill", "Payment received, thank you"],
    ),
    (
        "Fibrewave Broadband",
        "billing@fibrewave.example",
        12,
        0.85,
        True,
        [
            "Your Fibrewave bill",
            "Upgrade to full fibre",
            "Planned maintenance in your area",
        ],
    ),
    (
        "Northbank",
        "alerts@northbank.example",
        30,
        0.8,
        False,
        [
            "Your statement is ready",
            "A payment has left your account",
            "New payee added",
        ],
    ),
    (
        "SkyHop Airways",
        "bookings@skyhop.example",
        8,
        0.95,
        True,
        [
            "Your booking confirmation",
            "Check in now for your flight",
            "Fares from 29.99",
        ],
    ),
    (
        "RailNorth Tickets",
        "tickets@railnorth.example",
        10,
        0.95,
        True,
        ["Your e-ticket", "Your journey receipt", "Delay Repay: claim now"],
    ),
    (
        "CloudVault",
        "no-reply@accounts.cloudvault.example",
        15,
        0.7,
        False,
        [
            "New sign-in to your account",
            "Your storage is 80% full",
            "Verify your email address",
        ],
    ),
    (
        "FriendGrid",
        "notifications@friendgrid.example",
        150,
        0.05,
        True,
        [
            "You have 3 new notifications",
            "Someone mentioned you",
            "Memories from this day",
        ],
    ),
    (
        "Pawprint Vets",
        "reminders@pawprint-vets.example",
        6,
        0.95,
        False,
        ["Booster jab due", "Flea and worm reminder", "Appointment confirmed"],
    ),
    (
        "Lift Lab Gym",
        "members@liftlab.example",
        20,
        0.4,
        True,
        [
            "Class timetable changes",
            "Bring a friend for free",
            "Your membership payment",
        ],
    ),
    (
        "Alex Morgan",
        "alex.morgan@mailbox.example",
        25,
        1.0,
        False,
        ["Weekend plans?", "Photos from Saturday", "Re: that recipe"],
    ),
    (
        "Sam Taylor",
        "sam.taylor@mailbox.example",
        15,
        1.0,
        False,
        ["Quick question", "Re: house stuff", "Lunch next week?"],
    ),
]

FOLDERS = ["Inbox", "Archive", "Drafts", "Sent Items", "Deleted Items", "Junk Email"]

# Made-up user folders for `survey --demo`: path -> sender addresses filed there.
DEMO_TREE = {
    "Inbox/Running": ["team@northernrunning.example"],
    "Inbox/Climbing": ["info@cragandchalk.example"],
    "Inbox/Friends": ["alex.morgan@mailbox.example"],
    "Inbox/Friends/Sam": ["sam.taylor@mailbox.example"],
    "Sport & Events": ["members@liftlab.example"],
}


def demo_messages(
    seed: int = 7, years: float = 3.0, now: datetime | None = None
) -> list[Message]:
    rng = random.Random(seed)
    now = now or datetime.now(UTC)
    messages: list[Message] = []
    for name, address, per_year, read_rate, unsub, subjects in SENDERS:
        for _ in range(int(per_year * years * rng.uniform(0.15, 0.35))):
            received = now - timedelta(
                minutes=rng.randint(60, int(years * 365 * 24 * 60))
            )
            domain = address.split("@")[1]
            messages.append(
                Message(
                    id=f"demo-{len(messages):05d}",
                    sender=address,
                    name=name,
                    subject=rng.choice(subjects),
                    received=received,
                    is_read=rng.random() < read_rate,
                    flagged=rng.random() < 0.02,
                    preview="Example message used for demos. No real content.",
                    unsubscribe=f"https://{domain}/unsubscribe?u=demo" if unsub else "",
                )
            )
    messages.sort(key=lambda m: m.received, reverse=True)
    return messages


class FakeClient:
    """Same surface as GraphClient, backed by memory."""

    def __init__(self, messages: list[Message] | None = None):
        self._messages = {
            m.id: m for m in (messages if messages is not None else demo_messages())
        }
        self._location = {mid: "folder-inbox" for mid in self._messages}
        self._folders = {
            name: f"folder-{name.lower().replace(' ', '-')}" for name in FOLDERS
        }
        self._rules: list[dict] = []
        # User folders: path -> id. Their mail starts in the inbox unless placed by place_demo_tree().
        self._tree: dict[str, str] = {}

    def place_demo_tree(self) -> None:
        """File some senders into DEMO_TREE folders, like a mailbox someone has organised."""
        for path in DEMO_TREE:
            self._tree[path] = "folder-" + path.lower().replace("/", "-").replace(
                " ", "-"
            )
        for mid, message in self._messages.items():
            for path, senders in DEMO_TREE.items():
                if message.sender in senders:
                    self._location[mid] = self._tree[path]

    def folder_tree(self, skip: set[str] = frozenset()):
        paths = {"Inbox": "folder-inbox", **self._tree}
        found = []
        for path, fid in paths.items():
            if fid in skip:
                continue
            here = [m for m, loc in self._location.items() if loc == fid]
            children = sum(
                1
                for p in paths
                if p.startswith(path + "/") and p.count("/") == path.count("/") + 1
            )
            found.append(
                Folder(
                    fid,
                    path,
                    len(here),
                    sum(not self._messages[m].is_read for m in here),
                    children,
                )
            )
        return found

    def folder_messages(self, folder_id: str) -> Iterator[Message]:
        for mid, message in self._messages.items():
            if self._location[mid] == folder_id:
                yield message

    def inbox_messages(self) -> Iterator[Message]:
        for mid, message in self._messages.items():
            if self._location[mid] == "folder-inbox":
                yield message

    def folders(self) -> dict[str, str]:
        return dict(self._folders)

    def well_known_folder_id(self, name: str) -> str:
        return f"folder-{name.lower()}"

    def create_folder(self, name: str) -> str:
        self._folders[name] = f"folder-{name.lower().replace(' ', '-')}"
        self._tree[name] = self._folders[name]
        return self._folders[name]

    def create_child_folder(self, parent_id: str, name: str) -> str:
        paths = {"folder-inbox": "Inbox", **{fid: p for p, fid in self._tree.items()}}
        path = f"{paths[parent_id]}/{name}"
        self._tree[path] = "folder-" + path.lower().replace("/", "-").replace(" ", "-")
        return self._tree[path]

    def move_messages(self, ids: list[str], destination_id: str) -> list[MoveResult]:
        results = []
        for mid in ids:
            if mid in self._location:
                self._location[mid] = destination_id
                results.append(MoveResult(mid, mid))
            else:
                results.append(MoveResult(mid, None, "Message not found"))
        return results

    def delete_folder(self, folder_id: str) -> None:
        if any(loc == folder_id for loc in self._location.values()):
            raise RuntimeError("folder not empty")
        self._tree = {p: fid for p, fid in self._tree.items() if fid != folder_id}

    def mark_read(self, ids: list[str]) -> list[MoveResult]:
        out = []
        for mid in ids:
            if mid in self._messages:
                self._messages[mid].is_read = True
                out.append(MoveResult(mid, mid))
            else:
                out.append(MoveResult(mid, None, "Message not found"))
        return out

    def rules(self) -> list[dict]:
        return list(self._rules)

    def create_rule(self, rule: dict) -> dict:
        self._rules.append(rule)
        return rule
