"""Email-to-ticket (INTAKE-003).

The From address becomes the originating Requester identity.
[SCAFFOLDING] Open Issues NOT decided here:
  - threading (INTAKE-005): every email creates a new Ticket; threading
    headers are stored in inbound_email so the decision can be applied later.
  - malformed email: rejected (caller returns 422), nothing is created.
"""
import sqlite3
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr

from .intake import IntakeChannel, InvalidSubmission, TicketSubmission, create_ticket


class UnparseableEmail(ValueError):
    pass


def _text_body(msg) -> str | None:
    body = msg.get_body(preferencelist=("plain", "html"))
    if body is None:
        return None
    try:
        return body.get_content()
    except Exception:
        return None


def ingest_raw_email(conn: sqlite3.Connection, raw: bytes) -> int:
    try:
        msg = BytesParser(policy=policy.default).parsebytes(raw)
        from_header = str(msg.get("From", "") or "")
    except Exception as exc:  # noqa: BLE001
        raise UnparseableEmail(f"Cannot parse email: {exc}") from exc

    _, from_addr = parseaddr(from_header)
    if not from_addr or "@" not in from_addr:
        raise UnparseableEmail("Missing or invalid From address.")

    submission = TicketSubmission(
        requester_email=from_addr,
        subject=str(msg.get("Subject", "") or ""),
        description=_text_body(msg),
    )
    try:
        with conn:
            ticket_id = create_ticket(conn, submission, IntakeChannel.EMAIL)
            conn.execute(
                "INSERT INTO inbound_email (ticket_id, from_address, message_id, in_reply_to, references_hdr) "
                "VALUES (?, ?, ?, ?, ?)",
                (ticket_id, from_addr, msg.get("Message-ID"), msg.get("In-Reply-To"), msg.get("References")),
            )
    except InvalidSubmission as exc:
        raise UnparseableEmail(str(exc)) from exc
    return ticket_id
