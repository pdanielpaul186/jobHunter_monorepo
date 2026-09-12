import asyncio
from typing import List, Optional
import structlog

from app.config import get_settings
from app import constants as C

settings = get_settings()
logger = structlog.get_logger()


async def send_job_digest_email(
    to_email: str, user_name: str, jobs: List[dict]
) -> bool:
    """Send digest via plain SMTP (stdlib smtplib — fully open-source)."""
    if not settings.SMTP_HOST or not settings.SMTP_USER:
        logger.info("email_skipped_no_smtp", to=to_email, job_count=len(jobs))
        return False
    try:
        import smtplib
        from email.mime.multipart import MIMEMultipart
        from email.mime.text import MIMEText
        from email.utils import formataddr

        listed = jobs[: C.EMAIL_DIGEST_LIMIT]
        rows = "".join(
            f"<tr>"
            f"<td style='padding:8px;border:1px solid #e5e7eb;'><b>{j.get('title')}</b><br>"
            f"<span style='color:#6b7280;font-size:12px;'>{j.get('company')} • {j.get('location')}</span></td>"
            f"<td style='padding:8px;border:1px solid #e5e7eb;text-align:center;'><b>{j.get('score')}</b></td>"
            f"<td style='padding:8px;border:1px solid #e5e7eb;font-size:12px;'>{(j.get('matched') or '')}</td>"
            f"<td style='padding:8px;border:1px solid #e5e7eb;text-align:center;'><a href='{j.get('url', '#')}'>Apply →</a></td>"
            f"</tr>"
            for j in listed
        )
        extra = (
            f"<p style='color:#6b7280;'>+ {len(jobs) - len(listed)} more in your dashboard.</p>"
            if len(jobs) > len(listed)
            else ""
        )
        html = (
            f"<div style='font-family:Arial,sans-serif;max-width:640px;margin:0 auto;'>"
            f"<h2 style='color:#1a1a2e;'>🦞 Job Hunter digest</h2>"
            f"<p>Hi {user_name},</p>"
            f"<p><b>{len(jobs)} new job{'s' if len(jobs) != 1 else ''}</b> matched your skills "
            f"and cleared your threshold in the latest scrape.</p>"
            f"<table style='border-collapse:collapse;width:100%;font-size:14px;'>"
            f"<tr style='background:#f1f5f9;'>"
            f"<th style='padding:8px;border:1px solid #e5e7eb;text-align:left;'>Job</th>"
            f"<th style='padding:8px;border:1px solid #e5e7eb;'>Match</th>"
            f"<th style='padding:8px;border:1px solid #e5e7eb;text-align:left;'>Matched skills</th>"
            f"<th style='padding:8px;border:1px solid #e5e7eb;'>Link</th></tr>"
            f"{rows}</table>{extra}"
            f"<p style='color:#6b7280;font-size:12px;'>Review everything — including below-threshold jobs — "
            f"in your dashboard. Happy hunting!</p></div>"
        )

        msg = MIMEMultipart("alternative")
        msg["Subject"] = f"Job Hunter: {len(jobs)} new matches"
        msg["From"] = formataddr((settings.SMTP_FROM_NAME, settings.SMTP_FROM))
        msg["To"] = to_email
        msg.attach(MIMEText(html, "html"))

        def _send_once():
            with smtplib.SMTP(
                settings.SMTP_HOST, settings.SMTP_PORT, timeout=30
            ) as server:
                if settings.SMTP_STARTTLS:
                    server.starttls()
                if settings.SMTP_PASS:
                    server.login(settings.SMTP_USER, settings.SMTP_PASS)
                server.sendmail(settings.SMTP_FROM, [to_email], msg.as_string())

        loop = asyncio.get_event_loop()
        # Mailjet rate-limits (HTTP 429 / SMTP 4xx throttling): back off and retry
        max_attempts = C.EMAIL_MAX_RETRIES
        for attempt in range(1, max_attempts + 1):
            try:
                await loop.run_in_executor(None, _send_once)
                logger.info("email_sent", to=to_email, job_count=len(jobs))
                return True
            except smtplib.SMTPResponseException as e:
                if 400 <= e.smtp_code < 500 and attempt < max_attempts:
                    wait = C.EMAIL_RETRY_WAIT_SECONDS * attempt
                    logger.warning(
                        "email_throttled",
                        to=to_email,
                        code=e.smtp_code,
                        attempt=attempt,
                        wait_seconds=wait,
                    )
                    await asyncio.sleep(wait)
                    continue
                raise
        return False
    except Exception as e:
        logger.error("email_failed", error=str(e)[:200])
        return False


async def send_whatsapp_via_openclaw(to_whatsapp_id: str, message: str) -> bool:
    import httpx

    try:
        async with httpx.AsyncClient(timeout=C.NOTIFICATION_HTTP_TIMEOUT) as client:
            resp = await client.post(
                f"{settings.OPENCLAW_BASE_URL}/api/send",
                json={"to": to_whatsapp_id, "message": message},
            )
            return resp.status_code == 200
    except Exception as e:
        logger.warning("whatsapp_send_failed", error=str(e))
        return False


def format_job_digest_whatsapp(jobs: List[dict]) -> str:
    lines = [f"*{len(jobs)} new jobs* above threshold:\n"]
    for j in jobs[: C.WHATSAPP_DIGEST_LIMIT]:
        lines.append(
            f"• *{j.get('title')}* @ {j.get('company')} ({j.get('location')}) — {j.get('score')}"
        )
    return "\n".join(lines)
