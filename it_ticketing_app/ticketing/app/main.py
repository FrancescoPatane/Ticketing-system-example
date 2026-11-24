"""Internal IT Ticketing System - FastAPI prototype implementing SPEC.md v0.1.1."""
import hmac
import secrets
import sqlite3
from pathlib import Path

from fastapi import Depends, FastAPI, Form, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from starlette.middleware.sessions import SessionMiddleware

from . import oidc
from .config import Settings
from .db import connect, init_db
from .email_intake import UnparseableEmail, ingest_raw_email
from .intake import IntakeChannel, InvalidSubmission, TicketSubmission, create_ticket

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


class NotAuthenticated(Exception):
    pass


class ApiTicketIn(BaseModel):
    requester_email: str
    subject: str | None = None
    description: str | None = None


def _secure_eq(a: str | None, b: str) -> bool:
    return bool(b) and a is not None and hmac.compare_digest(a.encode(), b.encode())


def resolve_agent(conn: sqlite3.Connection, settings: Settings, ident: oidc.Identity) -> int | None:
    """Map a verified IdP identity to an Agent row, or None (= deny).

    [SCAFFOLDING] Provisioning/tenant restriction is an Open Issue.
    Prototype policy: verified email + allowed domain => JIT create/update.
    """
    if not ident.email_verified or "@" not in ident.email:
        return None
    if ident.email.rsplit("@", 1)[1].lower() not in settings.agent_email_domains:
        return None
    if ident.idp == "GOOGLE" and settings.google_hosted_domain and ident.hosted_domain != settings.google_hosted_domain:
        return None
    with conn:
        conn.execute(
            "INSERT INTO agent (idp, idp_subject, email, display_name) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (idp, idp_subject) DO UPDATE SET email = excluded.email, "
            "display_name = excluded.display_name, "
            "last_login_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')",
            (ident.idp, ident.subject, ident.email, ident.name),
        )
    row = conn.execute("SELECT id FROM agent WHERE idp = ? AND idp_subject = ?", (ident.idp, ident.subject)).fetchone()
    return row["id"]


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    if not settings.secret_key:
        raise RuntimeError("SECRET_KEY must be set (signs the Agent session cookie).")
    init_db(settings.db_path, settings.org_name)

    app = FastAPI(title="Internal IT Ticketing System")
    app.add_middleware(SessionMiddleware, secret_key=settings.secret_key, max_age=settings.session_max_age,
                       same_site="lax", https_only=settings.https_only_cookies)

    def get_conn():
        conn = connect(settings.db_path)
        try:
            yield conn
        finally:
            conn.close()

    # ---- AUTH-001 / AUTH-002: single gate for every Agent-facing route ----
    def require_agent(request: Request, conn: sqlite3.Connection = Depends(get_conn)) -> sqlite3.Row:
        agent_id = request.session.get("agent_id")
        agent = conn.execute("SELECT * FROM agent WHERE id = ?", (agent_id,)).fetchone() if agent_id else None
        if agent is None:
            request.session.pop("agent_id", None)
            raise NotAuthenticated()
        return agent

    @app.exception_handler(NotAuthenticated)
    async def _not_auth(request: Request, _exc: NotAuthenticated):
        return RedirectResponse("/login", status_code=303)

    # ------------------------- INTAKE-001: Web Portal -------------------------
    # [SCAFFOLDING] Requester authentication is TBD (AUTH-003): the portal is
    # open and the Requester types their email address.
    @app.get("/", response_class=HTMLResponse)
    def portal(request: Request):
        return TEMPLATES.TemplateResponse(request, "portal.html", {"error": None, "form": {}})

    @app.post("/tickets", response_class=HTMLResponse)
    def portal_submit(request: Request, requester_email: str = Form(""), subject: str = Form(""),
                      description: str = Form(""), conn: sqlite3.Connection = Depends(get_conn)):
        form = {"requester_email": requester_email, "subject": subject, "description": description}
        try:
            with conn:
                ticket_id = create_ticket(conn, TicketSubmission(**form), IntakeChannel.WEB_PORTAL)
        except InvalidSubmission as exc:
            return TEMPLATES.TemplateResponse(request, "portal.html", {"error": str(exc), "form": form},
                                              status_code=422)
        return TEMPLATES.TemplateResponse(request, "portal_done.html", {"ticket_id": ticket_id}, status_code=201)

    # ---------------------------- INTAKE-002: API ----------------------------
    @app.post("/api/tickets", status_code=201)
    def api_create(payload: ApiTicketIn, x_api_key: str | None = Header(None),
                   conn: sqlite3.Connection = Depends(get_conn)):
        if not _secure_eq(x_api_key, settings.api_key):
            raise HTTPException(401, "Invalid or missing API key")
        try:
            with conn:
                ticket_id = create_ticket(conn, TicketSubmission(**payload.model_dump()), IntakeChannel.API)
        except InvalidSubmission as exc:
            raise HTTPException(422, str(exc))
        return {"ticket_id": ticket_id}

    # --------------------------- INTAKE-003: Email ---------------------------
    @app.post("/inbound/email", status_code=201)
    async def inbound_email(request: Request, x_inbound_token: str | None = Header(None)):
        if not _secure_eq(x_inbound_token, settings.inbound_email_token):
            raise HTTPException(401, "Invalid or missing inbound token")
        raw = await request.body()
        conn = connect(settings.db_path)
        try:
            ticket_id = ingest_raw_email(conn, raw)
        except UnparseableEmail as exc:
            return JSONResponse({"detail": str(exc)}, status_code=422)
        finally:
            conn.close()
        return {"ticket_id": ticket_id}

    # ---------------------------- Agent SSO login ----------------------------
    @app.get("/login", response_class=HTMLResponse)
    def login_page(request: Request):
        providers = [p for p in oidc.PROVIDERS if oidc.is_configured(settings, p)]
        return TEMPLATES.TemplateResponse(request, "login.html", {"providers": providers, "error": None})

    @app.get("/login/{provider}")
    def login_start(provider: str, request: Request):
        if provider not in oidc.PROVIDERS or not oidc.is_configured(settings, provider):
            raise HTTPException(404)
        state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        request.session["oidc"] = {"provider": provider, "state": state, "nonce": nonce}
        return RedirectResponse(oidc.build_authorization_url(settings, provider, state, nonce), status_code=303)

    @app.get("/auth/callback/{provider}")
    def login_callback(provider: str, request: Request, code: str | None = None, state: str | None = None,
                       conn: sqlite3.Connection = Depends(get_conn)):
        pending = request.session.pop("oidc", None)

        def deny(msg: str):
            request.session.pop("agent_id", None)
            providers = [p for p in oidc.PROVIDERS if oidc.is_configured(settings, p)]
            return TEMPLATES.TemplateResponse(request, "login.html", {"providers": providers, "error": msg},
                                              status_code=403)

        if not pending or pending["provider"] != provider or not code or not _secure_eq(state, pending["state"]):
            return deny("Sign-in failed or was cancelled.")
        try:
            ident = oidc.exchange_and_verify(settings, provider, code, pending["nonce"])
        except oidc.SSOError:
            return deny("Sign-in could not be verified with the identity provider.")
        agent_id = resolve_agent(conn, settings, ident)
        if agent_id is None:
            return deny("This account is not authorized for Agent access.")
        request.session.clear()
        request.session["agent_id"] = agent_id
        return RedirectResponse("/agent/tickets", status_code=303)

    @app.get("/logout")
    def logout(request: Request):
        request.session.clear()
        return RedirectResponse("/login", status_code=303)

    # --------------------- Agent-facing views (INTAKE-004) --------------------
    TICKET_SELECT = (
        "SELECT t.id, t.subject, t.description, t.intake_channel, t.created_at, r.email AS requester_email "
        "FROM ticket t JOIN requester r ON r.id = t.requester_id "
    )

    @app.get("/agent/tickets", response_class=HTMLResponse)
    def agent_tickets(request: Request, agent=Depends(require_agent), conn: sqlite3.Connection = Depends(get_conn)):
        tickets = conn.execute(TICKET_SELECT + "ORDER BY t.created_at DESC, t.id DESC").fetchall()
        return TEMPLATES.TemplateResponse(request, "agent_tickets.html", {"agent": agent, "tickets": tickets})

    @app.get("/agent/tickets/{ticket_id}", response_class=HTMLResponse)
    def agent_ticket(ticket_id: int, request: Request, agent=Depends(require_agent),
                     conn: sqlite3.Connection = Depends(get_conn)):
        ticket = conn.execute(TICKET_SELECT + "WHERE t.id = ?", (ticket_id,)).fetchone()
        if ticket is None:
            raise HTTPException(404)
        return TEMPLATES.TemplateResponse(request, "agent_ticket.html", {"agent": agent, "t": ticket})

    return app


def app_factory() -> FastAPI:  # uvicorn app.main:app_factory --factory
    return create_app()
