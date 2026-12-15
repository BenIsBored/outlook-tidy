"""Thin Microsoft Graph client: retries, paging and batched moves.

FakeClient in fake.py implements the same methods for --demo runs.
"""

import random
import time
from collections.abc import Iterator
from dataclasses import dataclass

import requests

from .config import GRAPH
from .models import Folder, Message, from_graph

RETRY_STATUSES = {429, 500, 502, 503, 504}
MAX_ATTEMPTS = 6
BATCH_SIZE = 20  # Graph's limit per $batch request

MESSAGE_FIELDS = (
    "id,from,subject,receivedDateTime,isRead,flag,bodyPreview,internetMessageHeaders"
)


class GraphError(RuntimeError):
    pass


@dataclass
class MoveResult:
    old_id: str
    new_id: str | None
    error: str | None = None


def _wait_seconds(response: requests.Response | None, attempt: int) -> float:
    if response is not None and response.headers.get("Retry-After", "").isdigit():
        return float(response.headers["Retry-After"])
    return min(60.0, 2**attempt) + random.random()


class GraphClient:
    def __init__(self, token: str):
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {token}",
                # Immutable IDs don't change when a message moves, which keeps undo simple.
                "Prefer": 'IdType="ImmutableId"',
            }
        )

    # --- low level -------------------------------------------------------

    def _request(self, method: str, url: str, **kwargs) -> dict:
        if url.startswith("/"):
            url = GRAPH + url
        response = None
        for attempt in range(MAX_ATTEMPTS):
            try:
                response = self.session.request(method, url, timeout=60, **kwargs)
            except requests.RequestException as exc:
                if attempt == MAX_ATTEMPTS - 1:
                    raise GraphError(f"Network error calling Graph: {exc}") from exc
                time.sleep(_wait_seconds(None, attempt))
                continue
            if response.status_code in RETRY_STATUSES and attempt < MAX_ATTEMPTS - 1:
                time.sleep(_wait_seconds(response, attempt))
                continue
            break
        assert response is not None
        if response.status_code == 401:
            raise GraphError(
                "Graph rejected the token (401). Run `outlook-tidy auth` again."
            )
        if not response.ok:
            try:
                detail = response.json().get("error", {}).get("message", response.text)
            except ValueError:
                detail = response.text
            raise GraphError(
                f"{method} {url} failed ({response.status_code}): {detail}"
            )
        return response.json() if response.content else {}

    def _paged(self, url: str, params: dict | None = None) -> Iterator[dict]:
        page = self._request("GET", url, params=params)
        while True:
            yield from page.get("value", [])
            next_link = page.get("@odata.nextLink")
            if not next_link:
                return
            page = self._request("GET", next_link)

    # --- messages --------------------------------------------------------

    def inbox_messages(self) -> Iterator[Message]:
        params = {
            "$select": MESSAGE_FIELDS,
            "$top": "100",
            "$orderby": "receivedDateTime desc",
        }
        for item in self._paged("/me/mailFolders/inbox/messages", params):
            yield from_graph(item)

    def folder_messages(self, folder_id: str) -> Iterator[Message]:
        params = {"$select": MESSAGE_FIELDS, "$top": "100"}
        for item in self._paged(f"/me/mailFolders/{folder_id}/messages", params):
            yield from_graph(item)

    def move_messages(self, ids: list[str], destination_id: str) -> list[MoveResult]:
        results: list[MoveResult] = []
        for start in range(0, len(ids), BATCH_SIZE):
            results.extend(
                self._move_batch(ids[start : start + BATCH_SIZE], destination_id)
            )
        return results

    def _move_batch(self, ids: list[str], destination_id: str) -> list[MoveResult]:
        pending = {str(i): message_id for i, message_id in enumerate(ids)}
        done: dict[str, MoveResult] = {}
        for attempt in range(MAX_ATTEMPTS):
            body = {
                "requests": [
                    {
                        "id": key,
                        "method": "POST",
                        "url": f"/me/messages/{message_id}/move",
                        "headers": {
                            "Content-Type": "application/json",
                            "Prefer": 'IdType="ImmutableId"',
                        },
                        "body": {"destinationId": destination_id},
                    }
                    for key, message_id in pending.items()
                ]
            }
            reply = self._request("POST", "/$batch", json=body)
            retry_after = 0.0
            for resp in reply.get("responses", []):
                key, status = resp["id"], resp["status"]
                if status in RETRY_STATUSES and attempt < MAX_ATTEMPTS - 1:
                    retry_after = max(
                        retry_after,
                        float(
                            (resp.get("headers") or {}).get("Retry-After", 2**attempt)
                        ),
                    )
                    continue
                message_id = pending.pop(key)
                if 200 <= status < 300:
                    done[key] = MoveResult(message_id, resp["body"]["id"])
                else:
                    error = (
                        (resp.get("body") or {})
                        .get("error", {})
                        .get("message", f"HTTP {status}")
                    )
                    done[key] = MoveResult(message_id, None, error)
            if not pending:
                break
            time.sleep(retry_after or 1)
        return [done[key] for key in sorted(done, key=int)]

    # --- folders ---------------------------------------------------------

    def folders(self) -> dict[str, str]:
        """Top-level folders as {display name: id}."""
        return {
            f["displayName"]: f["id"]
            for f in self._paged("/me/mailFolders", {"$top": "100"})
        }

    def folder_tree(self, skip: set[str] = frozenset()) -> list[Folder]:
        """Every folder under the mailbox root, depth first, minus `skip` ids and their children."""
        found: list[Folder] = []

        def walk(url: str, prefix: str) -> None:
            for f in self._paged(url, {"$top": "100"}):
                if f["id"] in skip:
                    continue
                path = f"{prefix}{f['displayName']}"
                found.append(
                    Folder(
                        f["id"],
                        path,
                        f.get("totalItemCount", 0),
                        f.get("unreadItemCount", 0),
                        f.get("childFolderCount", 0),
                    )
                )
                if f.get("childFolderCount"):
                    walk(f"/me/mailFolders/{f['id']}/childFolders", path + "/")

        walk("/me/mailFolders", "")
        return found

    def well_known_folder_id(self, name: str) -> str:
        return self._request(
            "GET", f"/me/mailFolders/{name}", params={"$select": "id"}
        )["id"]

    def create_folder(self, name: str) -> str:
        return self._request("POST", "/me/mailFolders", json={"displayName": name})[
            "id"
        ]

    def create_child_folder(self, parent_id: str, name: str) -> str:
        return self._request(
            "POST",
            f"/me/mailFolders/{parent_id}/childFolders",
            json={"displayName": name},
        )["id"]

    def delete_folder(self, folder_id: str) -> None:
        """Remove an (empty) folder. Callers must check it's empty first."""
        self._request("DELETE", f"/me/mailFolders/{folder_id}")

    def mark_read(self, ids: list[str]) -> list[MoveResult]:
        """Mark messages read in $batch calls. Results reuse MoveResult (new_id = id)."""
        results: list[MoveResult] = []
        for start in range(0, len(ids), BATCH_SIZE):
            chunk = ids[start : start + BATCH_SIZE]
            body = {
                "requests": [
                    {
                        "id": str(i),
                        "method": "PATCH",
                        "url": f"/me/messages/{mid}",
                        "headers": {"Content-Type": "application/json"},
                        "body": {"isRead": True},
                    }
                    for i, mid in enumerate(chunk)
                ]
            }
            for attempt in range(MAX_ATTEMPTS):
                reply = self._request("POST", "/$batch", json=body)
                statuses = {r["id"]: r["status"] for r in reply.get("responses", [])}
                if (
                    any(s in RETRY_STATUSES for s in statuses.values())
                    and attempt < MAX_ATTEMPTS - 1
                ):
                    time.sleep(_wait_seconds(None, attempt))
                    continue
                break
            for i, mid in enumerate(chunk):
                status = statuses.get(str(i), 0)
                ok = 200 <= status < 300
                results.append(
                    MoveResult(
                        mid, mid if ok else None, None if ok else f"HTTP {status}"
                    )
                )
        return results

    # --- rules -----------------------------------------------------------

    def rules(self) -> list[dict]:
        return list(self._paged("/me/mailFolders/inbox/messageRules"))

    def create_rule(self, rule: dict) -> dict:
        return self._request("POST", "/me/mailFolders/inbox/messageRules", json=rule)
