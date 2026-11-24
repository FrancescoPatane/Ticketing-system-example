"""Settings loaded from environment variables."""
import os
from dataclasses import dataclass, field


def _csv(name: str) -> tuple[str, ...]:
    raw = os.environ.get(name, "")
    return tuple(x.strip().lower() for x in raw.split(",") if x.strip())


@dataclass
class Settings:
    db_path: str = field(default_factory=lambda: os.environ.get("TICKETING_DB", "ticketing.db"))
    org_name: str = field(default_factory=lambda: os.environ.get("ORG_NAME", "My Organization"))
    secret_key: str = field(default_factory=lambda: os.environ.get("SECRET_KEY", ""))
    base_url: str = field(default_factory=lambda: os.environ.get("BASE_URL", "http://localhost:8000"))
    session_max_age: int = field(default_factory=lambda: int(os.environ.get("SESSION_MAX_AGE", "28800")))
    https_only_cookies: bool = field(default_factory=lambda: os.environ.get("HTTPS_ONLY_COOKIES", "false").lower() == "true")

    # --- Agent SSO (AUTH-001) ---
    google_client_id: str = field(default_factory=lambda: os.environ.get("GOOGLE_CLIENT_ID", ""))
    google_client_secret: str = field(default_factory=lambda: os.environ.get("GOOGLE_CLIENT_SECRET", ""))
    google_hosted_domain: str = field(default_factory=lambda: os.environ.get("GOOGLE_HOSTED_DOMAIN", ""))
    ms_client_id: str = field(default_factory=lambda: os.environ.get("MS_CLIENT_ID", ""))
    ms_client_secret: str = field(default_factory=lambda: os.environ.get("MS_CLIENT_SECRET", ""))
    ms_tenant_id: str = field(default_factory=lambda: os.environ.get("MS_TENANT_ID", "organizations"))

    # [SCAFFOLDING] Agent provisioning is an Open Issue. Prototype policy:
    # JIT-create an Agent on first SSO login only if the verified email domain
    # is in this list. Empty list => nobody gets Agent access (fail closed).
    agent_email_domains: tuple[str, ...] = field(default_factory=lambda: _csv("AGENT_EMAIL_DOMAINS"))

    # [SCAFFOLDING] API auth is an Open Issue. Shared key; empty => API disabled.
    api_key: str = field(default_factory=lambda: os.environ.get("API_KEY", ""))

    # [SCAFFOLDING] Email ingestion mechanism is implementer's choice.
    # Prototype: webhook receiving raw MIME, protected by a shared token.
    inbound_email_token: str = field(default_factory=lambda: os.environ.get("INBOUND_EMAIL_TOKEN", ""))
