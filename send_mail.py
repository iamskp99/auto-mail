#!/usr/bin/env python3
"""
Script to send cold emails via SMTP from CSV.
Supports Gmail, Outlook, and other SMTP servers.
Templates chosen by is_recruiter column: recruiter.txt (if 1) or default.txt (if 0).
"""

import csv
import os
import re
import smtplib
import sys
import time
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders
from typing import List, Optional, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATES_DIR = os.path.join(SCRIPT_DIR, "templates")
DEFAULT_TEMPLATE_PATH = os.path.join(TEMPLATES_DIR, "default.md")
RECRUITER_TEMPLATE_PATH = os.path.join(TEMPLATES_DIR, "recruiter.md")


def markdown_to_html(markdown: str) -> str:
    """Convert basic markdown to HTML (standard library only)."""
    html = markdown
    lines = html.split('\n')
    result_lines = []
    in_paragraph = False
    
    for line in lines:
        stripped = line.strip()
        
        # Headers
        if stripped.startswith('### '):
            result_lines.append(f'<h3>{stripped[4:]}</h3>')
            in_paragraph = False
        elif stripped.startswith('## '):
            result_lines.append(f'<h2>{stripped[3:]}</h2>')
            in_paragraph = False
        elif stripped.startswith('# '):
            result_lines.append(f'<h1>{stripped[2:]}</h1>')
            in_paragraph = False
        # Empty line
        elif not stripped:
            if in_paragraph:
                result_lines.append('</p>')
                in_paragraph = False
            result_lines.append('')
        else:
            # Bold: **text** or __text__
            line = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', line)
            line = re.sub(r'__(.+?)__', r'<strong>\1</strong>', line)
            # Italic: *text* or _text_ (but not if part of **)
            line = re.sub(r'(?<!\*)\*(?!\*)([^*]+?)(?<!\*)\*(?!\*)', r'<em>\1</em>', line)
            line = re.sub(r'(?<!_)_([^_]+?)(?<!_)_(?!_)', r'<em>\1</em>', line)
            # Links: [text](url)
            line = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'<a href="\2">\1</a>', line)
            
            if not in_paragraph:
                result_lines.append('<p>' + line)
                in_paragraph = True
            else:
                result_lines.append('<br>' + line)
    
    if in_paragraph:
        result_lines.append('</p>')
    
    return '\n'.join(result_lines)


def render_template(text: str, **kwargs: str) -> str:
    """Replace {{key}} placeholders with values. Keys are case-insensitive. Any remaining {{...}} (e.g. missing optional columns) become empty."""
    result = text
    for key, value in kwargs.items():
        if value is None:
            value = ""
        result = re.sub(
            re.compile(r"\{\{\s*" + re.escape(key) + r"\s*\}\}", re.IGNORECASE),
            str(value),
            result,
        )
    # Replace any remaining placeholders (e.g. {{job_link}} when column missing) with empty string
    result = re.sub(r"\{\{\s*[\w.]+\s*\}\}", "", result)
    return result


def load_template_file(path: str) -> Tuple[str, str]:
    """Load a markdown template file: first line = subject, rest = body (converted to HTML). Returns (subject, html_body)."""
    with open(path, encoding="utf-8") as f:
        lines = f.read().strip().split("\n")
    subject = lines[0] if lines else "Hello"
    body_markdown = "\n".join(lines[1:]) if len(lines) > 1 else ""
    # Convert markdown body to HTML
    body_html = markdown_to_html(body_markdown)
    return subject, body_html


def get_template_for_contact(
    is_recruiter: bool,
    custom_template_path: Optional[str] = None,
) -> Tuple[str, str]:
    """
    Get (subject_template, body_template) for a contact.
    - If custom_template_path is set, use that file.
    - Else if is_recruiter (CSV is_recruiter=1), use templates/recruiter.md.
    - Else use templates/default.md.
    """
    if custom_template_path and os.path.isfile(custom_template_path):
        return load_template_file(custom_template_path)
    if is_recruiter and os.path.isfile(RECRUITER_TEMPLATE_PATH):
        return load_template_file(RECRUITER_TEMPLATE_PATH)
    if os.path.isfile(DEFAULT_TEMPLATE_PATH):
        return load_template_file(DEFAULT_TEMPLATE_PATH)
    return "Hello", "Hi {{name}},\n\n[Your message. Use {{name}}, {{company}}, {{job_link}}.]"


def send_mail(
    to_email: str,
    subject: str,
    body: str,
    *,
    from_email: Optional[str] = None,
    smtp_host: Optional[str] = None,
    smtp_port: Optional[int] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
    use_tls: bool = True,
    attachments: Optional[List[str]] = None,
) -> None:
    """
    Send an email via SMTP.

    Args:
        to_email: Recipient email address.
        subject: Email subject.
        body: Email body (plain text or HTML).
        from_email: Sender email (defaults to username if not set).
        smtp_host: SMTP server host (e.g. smtp.gmail.com).
        smtp_port: SMTP port (587 for TLS, 465 for SSL).
        username: SMTP login (usually your email).
        password: SMTP password or app password.
        use_tls: Use STARTTLS (True for port 587).
        attachments: Optional list of file paths to attach.
    """
    from_email = from_email or username
    smtp_host = smtp_host or os.environ.get("SMTP_HOST", "smtp.gmail.com")
    smtp_port = smtp_port or int(os.environ.get("SMTP_PORT", "587"))
    username = username or os.environ.get("SMTP_USER")
    password = password or os.environ.get("SMTP_PASSWORD")

    if not username or not password:
        raise ValueError("SMTP username and password required (set SMTP_USER and SMTP_PASSWORD or pass as args)")

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = from_email or username
    msg["To"] = to_email

    # Body is already HTML (from markdown conversion or direct HTML)
    msg.attach(MIMEText(body, "html", "utf-8"))

    if attachments:
        for path in attachments:
            if not os.path.isfile(path):
                raise FileNotFoundError(f"Attachment not found: {path}")
            with open(path, "rb") as f:
                part = MIMEBase("application", "octet-stream")
                part.set_payload(f.read())
            encoders.encode_base64(part)
            part.add_header("Content-Disposition", "attachment", filename=os.path.basename(path))
            msg.attach(part)

    with smtplib.SMTP(smtp_host, smtp_port) as server:
        if use_tls:
            server.starttls()
        server.login(username, password)
        server.sendmail(from_email or username, to_email, msg.as_string())


def send_cold_emails(
    csv_path: str,
    *,
    email_column: str = "email",
    is_recruiter_column: str = "is_recruiter",
    custom_template_path: Optional[str] = None,
    delay_seconds: float = 60,
    **send_mail_kwargs: object,
) -> int:
    """
    Send personalized cold emails from a CSV contact list.
    Template: if is_recruiter=1 use templates/recruiter.txt, else templates/default.txt.
    Pass custom_template_path to use one template for all.

    CSV must have 'email' and 'is_recruiter' (1 or 0); other columns → {{name}}, {{company}}, {{job_link}}, etc.

    Returns the number of emails sent.
    """
    with open(csv_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or email_column not in reader.fieldnames:
            raise ValueError(f"CSV must have a column named '{email_column}'")
        rows = list(reader)

    sent = 0
    for i, row in enumerate(rows):
        to_email = (row.get(email_column) or "").strip()
        if not to_email or "@" not in to_email:
            continue
        raw = (row.get(is_recruiter_column) or "0").strip()
        is_recruiter = raw in ("1", "true", "yes", "y")
        subject_template, body_template = get_template_for_contact(is_recruiter, custom_template_path)
        context = {k.strip().lower(): (v or "").strip() for k, v in row.items()}
        context["email"] = to_email
        subject = render_template(subject_template, **context)
        body = render_template(body_template, **context)
        send_mail(
            to_email=to_email,
            subject=subject,
            body=body,
            **{k: v for k, v in send_mail_kwargs.items() if k != "username"},
        )
        sent += 1
        print(f"Email Sent Count : {sent} out of {len(rows)}")
        if i < len(rows) - 1 and delay_seconds > 0:
            time.sleep(delay_seconds)
    return sent


def _get_input(prompt: str, default: Optional[str] = None) -> str:
    """Get input from user with optional default."""
    if default:
        full_prompt = f"{prompt} [{default}]: "
    else:
        full_prompt = f"{prompt}: "
    value = input(full_prompt).strip()
    return value if value else (default or "")


def _get_attachments() -> List[str]:
    """Get attachment paths from user."""
    attachments = []
    while True:
        path = _get_input("Attachment path (press Enter to finish)", "")
        if not path:
            break
        attachments.append(path)
    return attachments


def main() -> None:
    """Run a cold email campaign from CSV."""
    print("Email Sender - Cold Outreach Tool")
    print("=" * 40)
    
    csv_path = "./contacts.csv"
    if not csv_path:
        print("Error: CSV file path is required", file=sys.stderr)
        sys.exit(1)
    
    template = _get_input("Custom template file (optional, press Enter to use default/recruiter)", "")
    template = template if template else None
    
    delay = 10.0
    attachments = [os.getenv("RESUME_PATH")]
    
    n = send_cold_emails(
        csv_path,
        custom_template_path=template,
        delay_seconds=delay,
        attachments=attachments if attachments else None,
    )
    print(f"\nDone. Sent {n} email(s).")


if __name__ == "__main__":
    main()
