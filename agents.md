# Project Overview
This project is an autonomous, human-in-the-loop AI Email Agent. It runs as a continuous 24/7 background worker. It listens to Gmail via IMAP `IDLE`, uses an LLM to categorize and draft replies, saves drafts to Supabase for PWA review, and sends approved emails via SMTP.

## Tech Stack
- **Language:** Python 3.11+
- **Core Paradigm:** Asynchronous programming (`asyncio`)
- **Email Fetching:** `aioimaplib` (Must be async, do NOT use synchronous `imaplib` or `imapclient`)
- **Email Sending:** `smtplib` / `email.mime`
- **Database / Memory:** Supabase (PostgreSQL) using the `supabase` Python SDK or `asyncpg`
- **Brain / LLM:** `openai` Python SDK (using `AsyncOpenAI` strictly)

## Architecture & Directory Structure
Enforce this structure when creating new files:
`/src/main.py` - The entry point and asyncio event loop manager.
`/src/listener/` - IMAP IDLE connection and raw email parsing logic.
`/src/llm/` - Prompts, routing, and Groq/OpenAI API calls.
`/src/db/` - Supabase connection and state tracking queries.
`/src/executor/` - SMTP sending logic.
`/.env` - Strictly for local secrets (do not commit).
`requirements.txt` - Python dependencies.

## Coding Rules & Best Practices

1. **Async-First Execution:** - This script runs on a single Render Background Worker. You must NEVER use synchronous, blocking network calls (like `requests.get` or standard `time.sleep`). 
   - Always use `aiohttp`, `asyncio.sleep`, and `await` to ensure the event loop is never blocked.
   
2. **Error Handling & Resilience:**
   - Because this is a 24/7 worker, the script must not crash on a single failed API call or a dropped IMAP connection. 
   - Wrap all network and API calls in robust `try/except` blocks.
   - Implement exponential backoff for reconnecting to Gmail if the IMAP `IDLE` socket drops.

3. **Security & Secrets:**
   - NEVER hardcode API keys, passwords, or database URLs.
   - Always load credentials using `os.environ.get()` from the `.env` file.

4. **Data State Integrity:**
   - Before processing any email, always check the Supabase `processed_emails` table using the email's `Message-ID` to prevent duplicate processing.
   - Only execute an SMTP send when the API approve endpoint is called (status `sent`).

## AI Agent Instructions (Cursor Guidelines)
- **Do not apologize or over-explain:** If I ask you to fix a bug, just output the corrected code.
- **Write modular code:** Keep functions small and single-purpose. 
- **Type Hinting:** Use strict Python type hints for all function arguments and return types.
- **Logging:** Use Python's built-in `logging` module instead of `print()` statements so the logs can be read cleanly in the Render dashboard.
- **Verification:** Before claiming a feature is complete, double-check that you haven't introduced any blocking synchronous code into an `async def` function.