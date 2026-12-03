"""Sign in to a personal Microsoft account with the device-code flow and cache the token."""

import os
from pathlib import Path

import msal

from .config import AUTHORITY, SCOPES, Settings


def _load_cache(path: Path) -> msal.SerializableTokenCache:
    cache = msal.SerializableTokenCache()
    if path.exists():
        cache.deserialize(path.read_text())
    return cache


def _save_cache(cache: msal.SerializableTokenCache, path: Path) -> None:
    if not cache.has_state_changed:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(cache.serialize())
    os.chmod(path, 0o600)  # the refresh token grants mailbox access


def get_token(settings: Settings, interactive: bool = True) -> str:
    """Return an access token, refreshing silently where possible."""
    cache_path = settings.cache_dir / "token.json"
    cache = _load_cache(cache_path)
    app = msal.PublicClientApplication(
        settings.client_id, authority=AUTHORITY, token_cache=cache
    )

    result = None
    accounts = app.get_accounts()
    if accounts:
        result = app.acquire_token_silent(SCOPES, account=accounts[0])

    if not result:
        if not interactive:
            raise SystemExit("Not signed in. Run `outlook-tidy auth` first.")
        flow = app.initiate_device_flow(scopes=SCOPES)
        if "user_code" not in flow:
            raise SystemExit(
                f"Couldn't start sign-in: {flow.get('error_description', flow)}"
            )
        print(flow["message"], flush=True)
        result = app.acquire_token_by_device_flow(flow)

    _save_cache(cache, cache_path)

    if "access_token" not in result:
        raise SystemExit(
            f"Sign-in failed: {result.get('error_description', result.get('error'))}"
        )
    return result["access_token"]
