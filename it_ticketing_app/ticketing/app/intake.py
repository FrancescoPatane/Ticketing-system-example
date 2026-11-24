"""Shared ticket-creation service.

Every intake channel (Web Portal, API, Email) calls create_ticket(), so the
resulting Tickets are identical except for intake_channel (INTAKE-004).
"""
import sqlite3
from dataclasses import dataclass
from email.utils import parseaddr
from enum import Enum


class IntakeChannel(str, Enum):
    WEB_PORTAL = "WEB_PORTAL"
    API = "API"
    EMAIL = "EMAIL"


class InvalidSubmission(ValueError):
    pass


@dataclass(frozen=True)
class TicketSubmission:
    requester_email: str
    subject: str | None = None       # [PROVISIONAL] field set is TBD
    description: str | None = None   # [PROVISIONAL] field set is TBD

    def normalized(self) -> "TicketSubmission":
        _, addr = parseaddr(self.requester_email or "")
        addr = addr.strip()
        if not addr or "@" not in addr or addr.startswith("@") or addr.endswith("@"):
            raise InvalidSubmission("A valid requester email address is required.")
        # Required content fields are TBD in SPEC.md, so only the requester
        # identity is enforced. Empty strings are stored as NULL.
        return TicketSubmission(
            requester_email=addr,
            subject=(self.subject or "").strip() or None,
            description=(self.description or "").strip() or None,
        )


def _get_or_create_requester(conn: sqlite3.Connection, email: str) -> int:
    conn.execute("INSERT OR IGNORE INTO requester (email) VALUES (?)", (email,))
    row = conn.execute("SELECT id FROM requester WHERE email = ? COLLATE NOCASE", (email,)).fetchone()
    return row["id"]


def create_ticket(conn: sqlite3.Connection, submission: TicketSubmission, channel: IntakeChannel) -> int:
    """Create a Ticket. Caller owns the transaction (use `with conn:`)."""
    sub = submission.normalized()
    requester_id = _get_or_create_requester(conn, sub.requester_email)
    cur = conn.execute(
        "INSERT INTO ticket (organization_id, requester_id, intake_channel, subject, description) "
        "VALUES (1, ?, ?, ?, ?)",
        (requester_id, IntakeChannel(channel).value, sub.subject, sub.description),
    )
    return cur.lastrowid
