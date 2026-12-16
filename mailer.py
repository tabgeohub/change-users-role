"""Send request forms to the configured admin mailbox."""

from __future__ import annotations

import logging
import os
import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path

logger = logging.getLogger(__name__)


def load_env_file():
    env_path = Path(__file__).with_name(".env")
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def mail_settings():
    load_env_file()
    host = (os.environ.get("SMTP_HOST") or "").strip()
    port_raw = (os.environ.get("SMTP_PORT") or "587").strip()
    try:
        port = int(port_raw)
    except ValueError:
        port = 587
    user = (os.environ.get("SMTP_USER") or "").strip()
    password = os.environ.get("SMTP_PASSWORD") or ""
    sender = (os.environ.get("SMTP_FROM") or user or "").strip()
    admin = (os.environ.get("ADMIN_EMAIL") or "").strip()
    tls = (os.environ.get("SMTP_TLS") or "true").strip().lower() not in {"0", "false", "no"}
    return {
        "host": host,
        "port": port,
        "user": user,
        "password": password,
        "from": sender,
        "admin_email": admin,
        "tls": tls,
        "configured": bool(host and admin and sender),
    }


def send_admin_email(subject: str, body: str, reply_to: str = ""):
    settings = mail_settings()
    if not settings["configured"]:
        raise RuntimeError("Admin email is not configured. Set ADMIN_EMAIL and SMTP_HOST in .env.")
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings["from"]
    message["To"] = settings["admin_email"]
    if reply_to:
        message["Reply-To"] = reply_to
    message.set_content(body)

    if settings["tls"]:
        context = ssl.create_default_context()
        with smtplib.SMTP(settings["host"], settings["port"], timeout=30) as smtp:
            smtp.starttls(context=context)
            if settings["user"]:
                smtp.login(settings["user"], settings["password"])
            smtp.send_message(message)
    else:
        with smtplib.SMTP(settings["host"], settings["port"], timeout=30) as smtp:
            if settings["user"]:
                smtp.login(settings["user"], settings["password"])
            smtp.send_message(message)
    return {"to": settings["admin_email"], "from": settings["from"]}
