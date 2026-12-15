"""Branded HTML and plain-text email templates for ForgeSight AI authentication."""

from __future__ import annotations

from datetime import UTC, datetime
from html import escape


def build_otp_email_bodies(
    *,
    otp_code: str,
    recipient_email: str,
    expiry_minutes: int,
    request_ip: str = "127.0.0.1",
    requested_at: datetime | None = None,
) -> tuple[str, str, str]:
    """Return `(subject, plain_text_body, html_body)` for the OTP verification email."""
    ts = (requested_at or datetime.now(UTC)).strftime("%Y-%m-%d %H:%M:%S UTC")
    subject = "Welcome to ForgeSight AI — Sign-In Verification Code"
    safe_email = escape(recipient_email)
    safe_code = escape(otp_code)
    safe_ip = escape(request_ip)
    safe_ts = escape(ts)

    plain = "\n".join(
        [
            subject,
            "",
            f"Hello {recipient_email},",
            "",
            "Use the 6-digit numeric verification code below to complete your sign-in:",
            "",
            f"    {otp_code}",
            "",
            f"Valid for {expiry_minutes} minute(s). Single-use only.",
            f"Request metadata: IP {request_ip} at {ts}",
            "",
            "SECURITY WARNING: Never share this code. ForgeSight AI admins never ask for OTPs.",
        ]
    )

    body_style = (
        "margin:0;padding:24px;background-color:#f1f5f9;"
        "font-family:'Segoe UI',Inter,Arial,sans-serif;color:#0f172a;"
    )
    table_style = (
        "max-width:560px;margin:0 auto;background:#ffffff;"
        "border:1px solid #cbd5e1;border-radius:14px;overflow:hidden;"
    )
    kicker_style = (
        "font-size:12px;letter-spacing:1.4px;text-transform:uppercase;"
        "color:#60a5fa;font-weight:700;"
    )
    code_box_style = (
        "margin:24px 0;padding:20px;text-align:center;background:#eff6ff;"
        "border:2px solid #0f62fe;border-radius:12px;"
    )
    code_span_style = (
        "display:inline-block;font-family:'Consolas','Courier New',monospace;"
        "font-size:34px;font-weight:800;letter-spacing:10px;color:#0f172a;"
    )
    meta_box_style = (
        "padding:12px 14px;background:#f8fafc;border:1px solid #e2e8f0;"
        "border-radius:8px;font-size:13px;color:#475569;margin-bottom:18px;"
    )
    warn_box_style = (
        "padding:12px 14px;background:#fef2f2;border-left:4px solid #dc2626;"
        "border-radius:6px;font-size:13px;color:#7f1d1d;"
    )

    html = f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>{escape(subject)}</title>
  </head>
  <body style="{body_style}">
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="{table_style}">
      <tr>
        <td style="background:#0f172a;padding:24px 28px;color:#ffffff;">
          <div style="{kicker_style}">FORGESIGHT AI &bull; ENTERPRISE IAM</div>
          <h1 style="margin:8px 0 0;font-size:20px;line-height:1.3;font-weight:700;color:#ffffff;">
            Welcome to ForgeSight AI — Sign-In Verification Code
          </h1>
        </td>
      </tr>
      <tr>
        <td style="padding:28px;">
          <p style="margin:0 0 16px;font-size:16px;line-height:1.5;color:#1e293b;">
            Hello <strong>{safe_email}</strong>,
          </p>
          <p style="margin:0 0 20px;font-size:15px;line-height:1.6;color:#334155;">
            Enter the 6-digit verification code below to access your industrial workspace:
          </p>
          <div style="{code_box_style}">
            <span style="{code_span_style}">{safe_code}</span>
          </div>
          <p style="margin:0 0 18px;font-size:14px;line-height:1.5;color:#475569;">
            <strong>Expires in {expiry_minutes} minute(s):</strong> Single-use only; invalid
            after {expiry_minutes} minutes or upon verification.
          </p>
          <div style="{meta_box_style}">
            <strong>Requesting Session Metadata:</strong><br />
            IP Address: <code>{safe_ip}</code> &bull; Timestamp: <code>{safe_ts}</code>
          </div>
          <div style="{warn_box_style}">
            <strong>Security Warning:</strong> Never share this code. Contact your Platform Super
            Admin immediately if you did not request this verification code.
          </div>
        </td>
      </tr>
    </table>
  </body>
</html>"""
    return subject, plain, html
