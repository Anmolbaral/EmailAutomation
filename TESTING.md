# Testing Guide

## Prerequisites

**Supabase schema:** Run migrations before the full flow test:

```bash
# In Supabase SQL Editor, run in order:
# 1. scripts/create_tables.sql
# 2. scripts/migrate_pwa.sql
```

This adds `account`, `summary`, `draft`, `full_email`, `urgency`, `sender_name` to `processed_emails`.

## Strategy

| Layer | Approach | Purpose |
|-------|----------|---------|
| **Unit** | `pytest` with no mocks | Parser, prompts — pure logic |
| **Integration** | `pytest` with mocked APIs | Inbound flow, LLM engine — verify wiring |
| **Security** | `tests/test_security.py` | Data leaks, injection, DoS, unwanted behaviors |
| **E2E** | `scripts/test_full_flow.py` | Full pipeline with real Supabase, OpenAI |

## Run Unit & Integration Tests

```bash
python3.11 -m pytest tests/ -v
```

Requires: `pytest`, `pytest-asyncio` (see `requirements.txt`).

## Run Full Flow Test

```bash
# Dry run (no external calls)
DRY_RUN=1 python3.11 -m scripts.test_full_flow

# Full flow: Supabase + OpenAI
python3.11 -m scripts.test_full_flow
```

**Note:** Ensure migrations are applied before running the full flow test.

## Test Coverage

- **Parser:** Plain, HTML, multipart emails; references; missing Message-ID; malformed; oversized
- **Prompts:** JSON format, user/regenerate prompt content
- **LLM engine:** `generate_draft`, `regenerate_draft` (mocked OpenAI); input truncation
- **Inbound flow:** Full pipeline with mocked DB, LLM; Supabase `update_to_drafted`
- **Security:** Config repr redaction, SMTP header injection, ReDoS, DB injection, prompt limits
- **Full flow:** Real Supabase, OpenAI; both Gmail accounts from `.env`
