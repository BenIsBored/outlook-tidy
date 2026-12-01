"""Paths and settings shared across commands."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")

# offline_access is added by MSAL automatically, so it isn't listed here.
SCOPES = ["Mail.ReadWrite", "MailboxSettings.ReadWrite"]
AUTHORITY = "https://login.microsoftonline.com/consumers"
GRAPH = "https://graph.microsoft.com/v1.0"


@dataclass(frozen=True)
class Settings:
    demo: bool = False

    @property
    def data_dir(self) -> Path:
        return PROJECT_ROOT / ("demo-data" if self.demo else "data")

    @property
    def log_dir(self) -> Path:
        return PROJECT_ROOT / "logs"

    @property
    def cache_dir(self) -> Path:
        return PROJECT_ROOT / ".cache"

    @property
    def client_id(self) -> str:
        value = os.environ.get("OUTLOOK_TIDY_CLIENT_ID", "").strip()
        if not value or value.startswith("00000000"):
            raise SystemExit(
                "OUTLOOK_TIDY_CLIENT_ID isn't set. Copy .env.example to .env and add the "
                "Application (client) ID from your app registration (see README)."
            )
        return value
