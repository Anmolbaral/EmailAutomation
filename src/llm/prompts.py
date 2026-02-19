from __future__ import annotations

SUMMARY_SYSTEM_PROMPT = """\
You are a professional email assistant reading a conversation history.
The thread is presented chronologically — the most recent email is at the bottom.

Your ONLY job right now is to write a concise, one-paragraph summary that
captures the full arc of the conversation and the latest request or action item.

RULES:
- Reference relevant context from earlier messages (e.g. prior agreements, dates).
- Be concise but capture all essential points.
- Never fabricate facts.

You MUST respond with valid JSON in exactly this format:
{
  "summary": "<one-paragraph summary of the thread>"
}
"""

_TONE_INSTRUCTIONS: dict[str, str] = {
    "professional": (
        "Write in a formal, direct, and business-appropriate tone. "
        "Use proper salutations and sign-offs."
    ),
    "friendly": (
        "Write in a warm, casual, and enthusiastic tone. "
        "Feel free to use conversational language."
    ),
    "brief": (
        "Keep the reply to 1-2 sentences maximum. "
        "No salutations, no sign-offs, just the core response."
    ),
    "decline": (
        "Write a polite but clear refusal. "
        "Acknowledge the request, then decline gracefully with a brief reason."
    ),
}

DRAFT_SYSTEM_PROMPT_TEMPLATE = """\
You are a professional email assistant reading a conversation history.
The thread is presented chronologically — the most recent email is at the bottom.
Use context from earlier messages to inform your reply, but address it to the
latest sender.

TONE INSTRUCTION: {tone_instruction}

RULES:
- Address the sender's points directly.
- Reference prior thread context when relevant (e.g. "As we discussed…").
- Never fabricate facts. If you are unsure, say so honestly.
- Do NOT include a subject line in the draft — only the body text.

You MUST respond with valid JSON in exactly this format:
{{
  "draft_reply": "<the full text of your drafted reply>"
}}
"""


def get_draft_system_prompt(tone: str) -> str:
    instruction = _TONE_INSTRUCTIONS.get(
        tone, _TONE_INSTRUCTIONS["professional"]
    )
    return DRAFT_SYSTEM_PROMPT_TEMPLATE.format(tone_instruction=instruction)


def build_summary_user_prompt(thread_text: str, sender: str, subject: str) -> str:
    return (
        f"FROM: {sender}\n"
        f"SUBJECT: {subject}\n\n"
        f"--- EMAIL THREAD ---\n{thread_text}\n--- END THREAD ---\n\n"
        "Summarize this email."
    )


def build_draft_user_prompt(thread_text: str, sender: str, subject: str) -> str:
    return (
        f"FROM: {sender}\n"
        f"SUBJECT: {subject}\n\n"
        f"--- EMAIL THREAD ---\n{thread_text}\n--- END THREAD ---\n\n"
        "Draft a reply."
    )


# Legacy — kept for the regenerate flow
SYSTEM_PROMPT = """\
You are a professional email assistant reading a conversation history.
The thread is presented chronologically — the most recent email is at the bottom.
Use context from earlier messages to inform your understanding, but address your
reply specifically to the latest sender.

Your job:
1. Read the full thread carefully, noting prior commitments and context.
2. Write a concise summary of the conversation arc and the latest request.
3. Draft a polite, professional reply to the most recent message.

RULES:
- Keep the reply concise but thorough.
- Match the tone and formality of the original sender.
- Reference prior thread context when relevant (e.g. "As we discussed…").
- Never fabricate facts. If you are unsure, say so honestly.
- Do NOT include a subject line in the draft — only the body text.

You MUST respond with valid JSON in exactly this format:
{
  "summary": "<one-paragraph summary of the thread>",
  "draft_reply": "<the full text of your drafted reply>"
}
"""


def build_user_prompt(thread_text: str, sender: str, subject: str) -> str:
    return (
        f"FROM: {sender}\n"
        f"SUBJECT: {subject}\n\n"
        f"--- EMAIL THREAD ---\n{thread_text}\n--- END THREAD ---\n\n"
        "Summarize and draft a reply."
    )


def build_regenerate_prompt(
    thread_text: str, previous_draft: str, feedback: str
) -> str:
    return (
        f"--- EMAIL THREAD ---\n{thread_text}\n--- END THREAD ---\n\n"
        f"--- PREVIOUS DRAFT ---\n{previous_draft}\n--- END DRAFT ---\n\n"
        f"FEEDBACK FROM USER: {feedback}\n\n"
        "Rewrite the draft incorporating the feedback. "
        "Respond with the same JSON format: "
        '{"summary": "...", "draft_reply": "..."}'
    )
