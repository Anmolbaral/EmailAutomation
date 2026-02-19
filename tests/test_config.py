"""Unit tests for config module."""
from __future__ import annotations

from unittest.mock import patch

import pytest

from src.config import Config, GmailAccount


def test_gmail_account_dataclass() -> None:
    """GmailAccount holds address and password."""
    acct = GmailAccount(address="a@b.com", app_password="secret")
    assert acct.address == "a@b.com"
    assert acct.app_password == "secret"


def test_config_from_env_single_account() -> None:
    """Config loads single Gmail account from env."""
    import os
    env = {
        "GMAIL_ADDRESS1": "user@gmail.com",
        "GMAIL_APP_PASSWORD1": "pass123",
        "GMAIL_ADDRESS2": "",  # Ensure only 1 account
        "GMAIL_APP_PASSWORD2": "",
        "SUPABASE_URL": "https://x.supabase.co",
        "SUPABASE_ANON_KEY": "anon",
        "OPENAI_API_KEY": "sk-x",
    }
    with patch.dict("os.environ", env, clear=False):
        cfg = Config.from_env()
        assert len(cfg.gmail_accounts) == 1
        assert cfg.gmail_accounts[0].address == "user@gmail.com"
        assert cfg.supabase_url == "https://x.supabase.co"


def test_config_from_env_multi_account() -> None:
    """Config loads multiple Gmail accounts."""
    with patch.dict(
        "os.environ",
        {
            "GMAIL_ADDRESS1": "a@gmail.com",
            "GMAIL_APP_PASSWORD1": "p1",
            "GMAIL_ADDRESS2": "b@gmail.com",
            "GMAIL_APP_PASSWORD2": "p2",
            "SUPABASE_URL": "https://x.supabase.co",
            "SUPABASE_ANON_KEY": "anon",
            "OPENAI_API_KEY": "sk-x",
        },
        clear=False,
    ):
        cfg = Config.from_env()
        assert len(cfg.gmail_accounts) == 2
        assert cfg.gmail_accounts[0].address == "a@gmail.com"
        assert cfg.gmail_accounts[1].address == "b@gmail.com"


def test_config_get_account_found() -> None:
    """get_account returns account when address matches."""
    cfg = Config(
        gmail_accounts=[
            GmailAccount(address="a@b.com", app_password="p1"),
            GmailAccount(address="b@a.com", app_password="p2"),
        ],
        supabase_url="",
        supabase_anon_key="",
        openai_api_key="",
    )
    acct = cfg.get_account("b@a.com")
    assert acct.address == "b@a.com"
    assert acct.app_password == "p2"


def test_config_get_account_not_found() -> None:
    """get_account raises ValueError when address not found."""
    cfg = Config(
        gmail_accounts=[GmailAccount(address="a@b.com", app_password="p1")],
        supabase_url="",
        supabase_anon_key="",
        openai_api_key="",
    )
    with pytest.raises(ValueError, match="No Gmail account found"):
        cfg.get_account("unknown@x.com")


def test_config_from_env_requires_at_least_one_account() -> None:
    """Config raises when no Gmail accounts configured."""
    with patch.dict(
        "os.environ",
        {
            "GMAIL_ADDRESS1": "",
            "GMAIL_APP_PASSWORD1": "",
            "SUPABASE_URL": "https://x.supabase.co",
            "SUPABASE_ANON_KEY": "anon",
            "OPENAI_API_KEY": "sk-x",
        },
        clear=False,
    ):
        with pytest.raises(EnvironmentError, match="GMAIL_ADDRESS"):
            Config.from_env()


def test_config_from_env_requires_supabase() -> None:
    """Config raises when Supabase URL missing."""
    with patch.dict(
        "os.environ",
        {
            "GMAIL_ADDRESS1": "a@gmail.com",
            "GMAIL_APP_PASSWORD1": "p1",
            "SUPABASE_URL": "",
            "SUPABASE_ANON_KEY": "anon",
            "OPENAI_API_KEY": "sk-x",
        },
        clear=False,
    ):
        with pytest.raises(EnvironmentError, match="SUPABASE"):
            Config.from_env()


def test_config_repr_redacts_secrets() -> None:
    """Config repr does not expose passwords."""
    cfg = Config(
        gmail_accounts=[GmailAccount(address="a@b.com", app_password="secret123")],
        supabase_url="",
        supabase_anon_key="",
        openai_api_key="",
    )
    r = repr(cfg)
    assert "secret123" not in r
    assert "1 accounts" in r or "accounts" in r
