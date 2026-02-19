"""API route tests: real DB integration + unit tests for route logic.

Integration tests hit real Supabase through the FastAPI test client.
Unit tests verify HTTP status codes and error handling with mocks.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from src.api import app
from src.db import client as db
from tests.conftest import skip_no_supabase, unique_message_id


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


# ── Real Supabase integration tests ─────────────────────────────────────

@pytest.mark.integration
@skip_no_supabase
@pytest.mark.asyncio
async def test_list_emails_real_db(supabase_cleanup: list[str]) -> None:
    """GET /api/emails returns drafts from real Supabase."""
    mid = unique_message_id()
    supabase_cleanup.append(mid)

    await db.insert_email(
        message_id=mid,
        sender="api-test@example.com",
        subject="API List Test",
        status="processing",
        account="test@gmail.com",
        sender_name="API",
    )
    await db.update_to_drafted(
        message_id=mid,
        summary="API test summary",
        draft="API test draft",
        full_email="API test full email",
        urgency="High",
        sender_name="API",
    )

    with TestClient(app) as tc:
        resp = tc.get("/api/emails")
    assert resp.status_code == 200
    data = resp.json()
    found = [e for e in data if e["message_id"] == mid]
    assert len(found) == 1
    assert found[0]["subject"] == "API List Test"
    assert found[0]["draft"] == "API test draft"
    assert found[0]["urgency"] == "High"


# ── Unit tests (mocked DB, verify HTTP behavior) ────────────────────────

def test_list_emails_empty(client: TestClient) -> None:
    """GET /api/emails returns empty list when no drafts."""
    with patch("src.api.routes.db.get_pending_drafts", new_callable=AsyncMock) as mock:
        mock.return_value = []
        resp = client.get("/api/emails")
    assert resp.status_code == 200
    assert resp.json() == []


def test_list_emails_formats_response(client: TestClient) -> None:
    """GET /api/emails returns correctly shaped objects."""
    with patch("src.api.routes.db.get_pending_drafts", new_callable=AsyncMock) as mock:
        mock.return_value = [
            {
                "message_id": "<m1@x>",
                "subject": "S1",
                "sender": "a@b.com",
                "sender_name": "Alice",
                "account": "me@gmail.com",
                "summary": "Summary",
                "draft": "Draft text",
                "full_email": "Full email",
                "urgency": "High",
            },
        ]
        resp = client.get("/api/emails")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    item = data[0]
    required_keys = {
        "message_id", "subject", "sender", "sender_name",
        "account", "summary", "draft", "full_email", "urgency",
    }
    assert required_keys.issubset(item.keys())
    assert item["urgency"] == "High"


def test_approve_missing_message_id(client: TestClient) -> None:
    """POST /api/approve returns 400 when message_id missing."""
    resp = client.post("/api/approve", json={})
    assert resp.status_code == 400
    assert "message_id" in resp.json()["detail"]


def test_approve_draft_not_found(client: TestClient) -> None:
    """POST /api/approve returns 404 when draft not found."""
    with patch(
        "src.api.routes.db.get_draft_by_message_id",
        new_callable=AsyncMock,
        return_value=None,
    ):
        resp = client.post("/api/approve", json={"message_id": "<nonexistent@x>"})
    assert resp.status_code == 404


def test_approve_success(client: TestClient) -> None:
    """POST /api/approve sends email and updates status."""
    row = {
        "message_id": "<m@x>",
        "sender": "them@example.com",
        "subject": "Hi",
        "account": "me@gmail.com",
        "draft": "My reply",
    }
    with (
        patch("src.api.routes.db.get_draft_by_message_id", new_callable=AsyncMock, return_value=row),
        patch("src.api.routes.send_reply", new_callable=AsyncMock) as mock_send,
        patch("src.api.routes.db.update_status", new_callable=AsyncMock) as mock_update,
        patch("src.api.routes.config") as mock_config,
    ):
        acct = MagicMock()
        acct.address = "me@gmail.com"
        acct.app_password = "pass"
        mock_config.get_account.return_value = acct
        resp = client.post("/api/approve", json={"message_id": "<m@x>"})

    assert resp.status_code == 200
    assert resp.json()["status"] == "sent"
    mock_send.assert_called_once()
    mock_update.assert_called_once_with("<m@x>", "sent")


def test_approve_with_edited_draft(client: TestClient) -> None:
    """POST /api/approve uses user-edited draft over DB draft."""
    row = {
        "message_id": "<m@x>",
        "sender": "them@example.com",
        "subject": "Hi",
        "account": "me@gmail.com",
        "draft": "Original DB draft",
    }
    with (
        patch("src.api.routes.db.get_draft_by_message_id", new_callable=AsyncMock, return_value=row),
        patch("src.api.routes.send_reply", new_callable=AsyncMock) as mock_send,
        patch("src.api.routes.db.update_status", new_callable=AsyncMock),
        patch("src.api.routes.config") as mock_config,
    ):
        acct = MagicMock()
        acct.address = "me@gmail.com"
        acct.app_password = "pass"
        mock_config.get_account.return_value = acct
        resp = client.post(
            "/api/approve",
            json={"message_id": "<m@x>", "draft": "User edited draft"},
        )

    assert resp.status_code == 200
    _, kwargs = mock_send.call_args
    assert kwargs.get("body") == "User edited draft" or mock_send.call_args[1].get("body") == "User edited draft"


def test_regenerate_missing_message_id(client: TestClient) -> None:
    """POST /api/regenerate returns 400 when message_id missing."""
    resp = client.post("/api/regenerate", json={})
    assert resp.status_code == 400


def test_regenerate_draft_not_found(client: TestClient) -> None:
    """POST /api/regenerate returns 404 when draft not found."""
    with patch(
        "src.api.routes.db.get_draft_by_message_id",
        new_callable=AsyncMock,
        return_value=None,
    ):
        resp = client.post("/api/regenerate", json={"message_id": "<nonexistent@x>"})
    assert resp.status_code == 404


def test_regenerate_success(client: TestClient) -> None:
    """POST /api/regenerate calls LLM and updates draft."""
    row = {
        "message_id": "<m@x>",
        "full_email": "Original email",
        "draft": "Old draft",
    }
    regen_result = MagicMock()
    regen_result.draft_reply = "New draft"
    regen_result.summary = "New summary"
    with (
        patch("src.api.routes.db.get_draft_by_message_id", new_callable=AsyncMock, return_value=row),
        patch("src.api.routes.regenerate_draft", new_callable=AsyncMock, return_value=regen_result),
        patch("src.api.routes.db.update_draft", new_callable=AsyncMock) as mock_update,
    ):
        resp = client.post("/api/regenerate", json={"message_id": "<m@x>", "feedback": "Be shorter"})

    assert resp.status_code == 200
    data = resp.json()
    assert data["draft"] == "New draft"
    assert data["summary"] == "New summary"
    mock_update.assert_called_once_with("<m@x>", "New draft", "New summary")


def test_serve_pwa_root(client: TestClient) -> None:
    """GET / serves the PWA HTML."""
    resp = client.get("/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]
    assert "Email Triage" in resp.text


def test_serve_manifest(client: TestClient) -> None:
    """GET /manifest.json serves the PWA manifest."""
    resp = client.get("/manifest.json")
    assert resp.status_code == 200
    data = resp.json()
    assert "name" in data or "short_name" in data
