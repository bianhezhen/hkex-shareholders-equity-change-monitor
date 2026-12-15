"""Centralized email/SMTP configuration for all mail-sending scripts."""

from __future__ import annotations

import os

from project_config import read_setting


def _parse_receivers(raw: str) -> list[str]:
    items = [x.strip() for x in raw.split(",")]
    return [x for x in items if x]


EMAIL_SENDER = read_setting("HKEX_EMAIL_SENDER", ".email_sender.local")
EMAIL_RECEIVERS = _parse_receivers(os.getenv("HKEX_EMAIL_RECEIVERS", ""))
if not EMAIL_RECEIVERS and EMAIL_SENDER:
    EMAIL_RECEIVERS = [EMAIL_SENDER]

SMTP_SERVER = os.getenv("HKEX_SMTP_SERVER", "smtp.163.com")
SMTP_PORT = int(os.getenv("HKEX_SMTP_PORT", "465"))
SMTP_PASSWORD = os.getenv("HKEX_EMAIL_PASS")


def validate_email_config() -> None:
    if not EMAIL_SENDER:
        raise RuntimeError("Set HKEX_EMAIL_SENDER or create .email_sender.local.")
    if not SMTP_PASSWORD:
        raise RuntimeError("Set HKEX_EMAIL_PASS to the SMTP app password.")
