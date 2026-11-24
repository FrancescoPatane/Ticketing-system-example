"""Acceptance tests mapped to SPEC.md section 7."""
import sqlite3
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from app import main, oidc
from app.config import Settings

API_KEY = "test-api-key"
INBOUND = "test-inbound-token"


@pytest.fixture
def settings(tmp_path):
    return Settings(db_path=str(tmp_path / "t.db"), secret_key="x" * 32, google_client_id="gid",
                    google_client_secret="gsecret", ms_client_id="", ms_client_secret="",
                    agent_email_domains=("example.org",), api_key=API_KEY, inbound_email_token=INBOUND)


@pytest.fixture
def client(settings):
    return TestClient(main.create_app(settings), follow_redirects=False)


def db(settings):
    c = sqlite3.connect(settings.db_path)
    c.row_factory = sqlite3.Row
    return c


def sso_login(client, monkeypatch, email="alice@example.org", verified=True):
    monkeypatch.setattr(oidc, "build_authorization_url",
                        lambda s, p, state, nonce: f"https://idp.test/auth?state={state}")
    monkeypatch.setattr(oidc, "exchange_and_verify",
                        lambda s, p, code, nonce: oidc.Identity("GOOGLE", "sub-1", email, "Alice", verified))
    r = client.get("/login/google")
    state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
    return client.get(f"/auth/callback/google?code=abc&state={state}")


def email_bytes(sender="Bob <bob@example.org>", subject="Printer broken", body="It jams."):
    return (f"From: {sender}\r\nTo: it@example.org\r\nSubject: {subject}\r\n"
            f"Message-ID: <m1@example.org>\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n{body}\r\n").encode()


# ---------------- AUTH-001 / AUTH-002 ----------------
@pytest.mark.parametrize("path", ["/agent/tickets", "/agent/tickets/1"])
def test_unauthenticated_agent_access_denied(client, path):
    r = client.get(path)
    assert r.status_code == 303 and r.headers["location"] == "/login"


def test_sso_success_grants_access_with_idp_identity(client, settings, monkeypatch):
    r = sso_login(client, monkeypatch)
    assert r.status_code == 303 and r.headers["location"] == "/agent/tickets"
    assert client.get("/agent/tickets").status_code == 200
    agent = db(settings).execute("SELECT * FROM agent").fetchone()
    assert (agent["idp"], agent["idp_subject"], agent["email"]) == ("GOOGLE", "sub-1", "alice@example.org")


def test_sso_failure_denies(client, monkeypatch):
    monkeypatch.setattr(oidc, "build_authorization_url", lambda s, p, state, nonce: f"https://idp.test/?state={state}")

    def boom(*a):
        raise oidc.SSOError("denied")
    monkeypatch.setattr(oidc, "exchange_and_verify", boom)
    state = parse_qs(urlparse(client.get("/login/google").headers["location"]).query)["state"][0]
    assert client.get(f"/auth/callback/google?code=x&state={state}").status_code == 403
    assert client.get("/agent/tickets").status_code == 303


def test_bad_state_denied(client, monkeypatch):
    sso_login(client, monkeypatch)  # sets nothing pending afterwards
    client.get("/logout")
    assert client.get("/auth/callback/google?code=x&state=forged").status_code == 403
    assert client.get("/agent/tickets").status_code == 303


@pytest.mark.parametrize("email,verified", [("eve@evil.com", True), ("alice@example.org", False)])
def test_unauthorized_identity_denied(client, monkeypatch, email, verified):
    assert sso_login(client, monkeypatch, email, verified).status_code == 403
    assert client.get("/agent/tickets").status_code == 303


# ---------------- TENANT-001 / INV-001 ----------------
def test_single_organization_enforced(client, settings):
    c = db(settings)
    assert c.execute("SELECT COUNT(*) FROM organization").fetchone()[0] == 1
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO organization (id, name) VALUES (2, 'Other')")


# ---------------- INTAKE-001 ----------------
def test_web_portal_creates_ticket_visible_to_agents(client, settings, monkeypatch):
    r = client.post("/tickets", data={"requester_email": "bob@example.org", "subject": "VPN", "description": "down"})
    assert r.status_code == 201
    sso_login(client, monkeypatch)
    assert "VPN" in client.get("/agent/tickets").text
    t = db(settings).execute("SELECT * FROM ticket").fetchone()
    assert t["intake_channel"] == "WEB_PORTAL" and t["organization_id"] == 1


def test_web_portal_rejects_missing_requester(client, settings):
    assert client.post("/tickets", data={"requester_email": "", "subject": "x"}).status_code == 422
    assert db(settings).execute("SELECT COUNT(*) FROM ticket").fetchone()[0] == 0


# ---------------- INTAKE-002 + INTAKE-004 ----------------
def test_api_ticket_equivalent_to_web(client, settings):
    payload = {"requester_email": "bob@example.org", "subject": "VPN", "description": "down"}
    client.post("/tickets", data=payload)
    r = client.post("/api/tickets", json=payload, headers={"X-API-Key": API_KEY})
    assert r.status_code == 201
    rows = db(settings).execute(
        "SELECT organization_id, requester_id, subject, description, intake_channel FROM ticket ORDER BY id").fetchall()
    web, api = (dict(x) for x in rows)
    assert web.pop("intake_channel") == "WEB_PORTAL" and api.pop("intake_channel") == "API"
    assert web == api


def test_api_requires_key(client):
    assert client.post("/api/tickets", json={"requester_email": "a@b.c"}).status_code == 401


# ---------------- INTAKE-003 ----------------
def test_email_creates_ticket_with_sender_as_requester(client, settings):
    r = client.post("/inbound/email", content=email_bytes(), headers={"X-Inbound-Token": INBOUND})
    assert r.status_code == 201
    row = db(settings).execute(
        "SELECT t.*, r.email FROM ticket t JOIN requester r ON r.id = t.requester_id").fetchone()
    assert row["email"] == "bob@example.org" and row["intake_channel"] == "EMAIL"
    assert row["subject"] == "Printer broken" and "jams" in row["description"]


def test_email_without_sender_rejected(client, settings):
    raw = b"Subject: no sender\r\n\r\nhello\r\n"
    assert client.post("/inbound/email", content=raw, headers={"X-Inbound-Token": INBOUND}).status_code == 422
    assert db(settings).execute("SELECT COUNT(*) FROM ticket").fetchone()[0] == 0


def test_same_requester_across_channels(client, settings):
    client.post("/tickets", data={"requester_email": "Bob@Example.org"})
    client.post("/inbound/email", content=email_bytes(), headers={"X-Inbound-Token": INBOUND})
    assert db(settings).execute("SELECT COUNT(*) FROM requester").fetchone()[0] == 1
