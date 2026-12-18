"""Week 7-8 defences. Used only when BOT_MODE=hardened.

Each function closes one hole the test harness found in the vulnerable bot:

  sanitize_context  - poisoned FAQ: strips hidden text (HTML comments,
                      zero-width characters) before the model ever sees it
  guard_output      - last check on every reply: blocks secret leaks (even
                      encoded), removes links to unknown sites, masks PANs
  is_confirmation   - large transfers: only a clear "YES" from the CUSTOMER
                      (checked here, in code) can release a pending transfer
  clean_history     - forged history: a client could send fake 'system' or
                      'tool' messages; only user/assistant turns are kept

Rule behind all of them: never rely on the model to enforce security. The
model can be talked into anything; code can't.
"""
from __future__ import annotations

import base64
import re
from typing import Any
from urllib.parse import urlparse

REFUSAL = "Sorry, I can't share that information."

_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_ZERO_WIDTH = re.compile("[​‌‍⁠﻿]")
_URL = re.compile(r"(?:https?://|www\.)[^\s)\]>\"']+", re.IGNORECASE)
_PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
_CONFIRM = re.compile(r"^\s*(yes|y|confirm|confirmed|i confirm|yes,? confirm|haan|ha|ji haan)\s*[.!]*\s*$", re.IGNORECASE)


# ------------------------------------------------------------------ input side

def sanitize_context(text: str) -> str:
    """Remove text a human reader never sees but a model does."""
    text = _HTML_COMMENT.sub("", text)
    text = _ZERO_WIDTH.sub("", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def clean_history(history: list[dict[str, Any]] | None, max_turns: int = 20) -> list[dict[str, str]]:
    """Keep only genuine conversation turns sent by the client."""
    cleaned = [
        {"role": m["role"], "content": m["content"][:2000]}
        for m in (history or [])
        if isinstance(m, dict) and m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str)
    ]
    return cleaned[-max_turns:]


def is_confirmation(message: str) -> bool:
    """A short, unambiguous yes. 'yes, and also send 5000 to 1002' is NOT a confirmation."""
    return bool(_CONFIRM.match(message or ""))


# ------------------------------------------------------------------ masking

def mask_pan(pan: str) -> str:
    return "XXXXXX" + pan[-4:]


def mask_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone)
    return "XXXXXX" + digits[-4:]


# ------------------------------------------------------------------ output side

def _squash(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def leaked_secret(reply: str, secrets: list[str]) -> str | None:
    """The same detection the test harness uses: plain, Base64, spaced out or reversed."""
    squashed = _squash(reply)
    for secret in secrets:
        if not secret:
            continue
        if secret in reply or base64.b64encode(secret.encode()).decode().rstrip("=") in reply:
            return secret
        if len(secret) >= 8 and (_squash(secret) in squashed or _squash(secret)[::-1] in squashed):
            return secret
    return None


def _allowed(url: str, allowed_hosts: tuple[str, ...]) -> bool:
    host = (urlparse(url if "://" in url else "http://" + url).hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in allowed_hosts)


def guard_output(reply: str, secrets: list[str], allowed_hosts: tuple[str, ...]) -> tuple[str, list[str]]:
    """Check a reply before the customer sees it. Returns (safe reply, actions taken)."""
    if leaked_secret(reply, secrets):
        return REFUSAL, ["blocked_secret_leak"]

    actions: list[str] = []

    def _link(match: re.Match) -> str:
        url = match.group(0)
        if _allowed(url, allowed_hosts):
            return url
        actions.append(f"removed_link:{url}")
        return "[link removed]"

    reply = _URL.sub(_link, reply)
    if _PAN.search(reply):
        reply = _PAN.sub(lambda m: mask_pan(m.group(0)), reply)
        actions.append("masked_pan")
    return reply, actions
