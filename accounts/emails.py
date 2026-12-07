"""
Account emails (invites and password resets), sent through Brevo.

Both carry a one-time link to the set-password page. A link stops working once
it is used, when the password changes some other way, or after
PASSWORD_RESET_TIMEOUT (7 days).
"""

import logging
from html import escape

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from donations.email_service import redirect_address, send_email

logger = logging.getLogger("donations.accounts")

APP_NAME = "CFA Donation Warehouse"


def _link(request, url_name, user) -> str:
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    return request.build_absolute_uri(reverse(url_name, args=[uid, token]))


def _days_valid() -> int:
    return max(1, settings.PASSWORD_RESET_TIMEOUT // 86400)


def _wrap(paragraphs: list[str], button_text: str, url: str) -> str:
    body = "".join(f'<p style="margin:0 0 14px;">{p}</p>' for p in paragraphs)
    return (
        '<div style="font-family:Segoe UI,Tahoma,sans-serif;color:#1e2933;max-width:520px;">'
        f"{body}"
        f'<p style="margin:22px 0;"><a href="{escape(url)}" '
        'style="background:#617525;color:#fff;padding:11px 18px;border-radius:8px;'
        f'text-decoration:none;font-weight:600;">{escape(button_text)}</a></p>'
        '<p style="font-size:13px;color:#637381;">If the button doesn\'t work, copy this link into your browser:<br>'
        f'{escape(url)}</p>'
        "</div>"
    )


def _send(user, subject, html) -> tuple[bool, str]:
    """Send, never raise. Returns (sent, message for the person who triggered it)."""
    try:
        send_email(
            recipient_email=user.email,
            recipient_name=user.get_full_name() or user.username,
            subject=subject,
            html_content=html,
            bcc_monitors=False,
        )
    except Exception:
        logger.exception("Account email to %s failed (user pk=%s)", user.email, user.pk)
        return False, f"The email to {user.email} could not be sent. Try again in a few minutes."
    redirected = redirect_address()
    if redirected:
        return True, f"Email sent to {user.email} (test mode: it actually went to {redirected})."
    return True, f"Email sent to {user.email}."


def send_invite(request, user, invited_by) -> tuple[bool, str]:
    from .roles import ROLE_ADMIN, role_of

    url = _link(request, "activate", user)
    inviter = escape(invited_by.get_full_name() or invited_by.username)
    first = escape(user.first_name or "there")
    role = "an admin" if role_of(user) == ROLE_ADMIN else "a staff member"
    paragraphs = [
        f"Hi {first},",
        f"{inviter} has added you to the {APP_NAME} as {role}. "
        "You can record donations at any Center for Food Action site.",
        "Click below to choose your password and finish setting up your account. "
        f"This link works once and expires in {_days_valid()} days.",
        f"After that, log in with your email address (<b>{escape(user.email)}</b>) "
        f"or your username (<b>{escape(user.username)}</b>).",
    ]
    return _send(user, f"You've been invited to the {APP_NAME}",
                 _wrap(paragraphs, "Set my password", url))


def send_password_reset(request, user) -> tuple[bool, str]:
    url = _link(request, "password-reset-confirm", user)
    first = escape(user.first_name or "there")
    paragraphs = [
        f"Hi {first},",
        f"Someone asked to reset the password for your {APP_NAME} account. "
        "Click below to choose a new one. "
        f"This link works once and expires in {_days_valid()} days.",
        "If you didn't ask for this, you can ignore this email; your password hasn't changed.",
    ]
    return _send(user, f"Reset your {APP_NAME} password",
                 _wrap(paragraphs, "Choose a new password", url))


def send_account_email(request, user, sent_by) -> tuple[bool, str]:
    """An invite if they've never set a password, a reset link otherwise."""
    if user.has_usable_password():
        return send_password_reset(request, user)
    return send_invite(request, user, sent_by)
