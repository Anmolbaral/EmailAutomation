from __future__ import annotations

import os
import logging
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

logger = logging.getLogger(__name__)

_ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(_ENV_PATH)


@dataclass(frozen=True, slots=True)
class GmailAccount:
    address: str
    app_password: str


@dataclass(frozen=True, slots=True)
class Config:
    gmail_accounts: list[GmailAccount]
    supabase_url: str
    supabase_anon_key: str
    openai_api_key: str

    def get_account(self, address: str) -> GmailAccount:
        for acct in self.gmail_accounts:
            if acct.address == address:
                return acct
        raise ValueError(f"No Gmail account found for address: {address!r}")

    def __repr__(self) -> str:
        """Redact secrets; never expose passwords or API keys."""
        return (
            f"Config(gmail_accounts=[{len(self.gmail_accounts)} accounts], "
            f"supabase_url={self.supabase_url!r}, supabase_anon_key='***', "
            "openai_api_key='***')"
        )

    @classmethod
    def from_env(cls) -> Config:
        gmail_accounts: list[GmailAccount] = []
        for n in range(1, 100):
            addr = os.environ.get(f"GMAIL_ADDRESS{n}", "").strip()
            pwd = os.environ.get(f"GMAIL_APP_PASSWORD{n}", "").strip()
            if not addr or not pwd:
                break
            gmail_accounts.append(GmailAccount(address=addr, app_password=pwd))

        if not gmail_accounts:
            raise EnvironmentError(
                "At least one GMAIL_ADDRESS{N} and GMAIL_APP_PASSWORD{N} pair is required"
            )

        required = {
            "SUPABASE_URL": "supabase_url",
            "SUPABASE_ANON_KEY": "supabase_anon_key",
            "OPENAI_API_KEY": "openai_api_key",
        }

        values: dict = {"gmail_accounts": gmail_accounts}
        missing: list[str] = []

        for env_key, field_name in required.items():
            val = os.environ.get(env_key, "").strip()
            if not val:
                missing.append(env_key)
            values[field_name] = val

        if missing:
            raise EnvironmentError(
                f"Missing required environment variables: {', '.join(missing)}"
            )

        return cls(**values)


def _load_config() -> Config:
    try:
        return Config.from_env()
    except EnvironmentError:
        logger.warning("Config not fully loaded — some env vars are missing")
        raise


config = _load_config()
