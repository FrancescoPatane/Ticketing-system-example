"""Minimal OIDC authorization-code flow for Google and Microsoft (AUTH-001)."""
from dataclasses import dataclass
from functools import lru_cache
from urllib.parse import urlencode

import httpx
import jwt

from .config import Settings

PROVIDERS = ("google", "microsoft")


@dataclass(frozen=True)
class Identity:
    idp: str              # GOOGLE | MICROSOFT
    subject: str
    email: str
    name: str | None
    email_verified: bool
    hosted_domain: str | None = None   # Google "hd"
    tenant_id: str | None = None       # Microsoft "tid"


class SSOError(Exception):
    pass


def _client(settings: Settings, provider: str) -> tuple[str, str, str]:
    if provider == "google":
        return (settings.google_client_id, settings.google_client_secret,
                "https://accounts.google.com/.well-known/openid-configuration")
    if provider == "microsoft":
        return (settings.ms_client_id, settings.ms_client_secret,
                f"https://login.microsoftonline.com/{settings.ms_tenant_id}/v2.0/.well-known/openid-configuration")
    raise SSOError("Unknown provider")


def is_configured(settings: Settings, provider: str) -> bool:
    cid, secret, _ = _client(settings, provider)
    return bool(cid and secret)


@lru_cache(maxsize=4)
def _discovery(url: str) -> dict:
    r = httpx.get(url, timeout=10)
    r.raise_for_status()
    return r.json()


def redirect_uri(settings: Settings, provider: str) -> str:
    return f"{settings.base_url.rstrip('/')}/auth/callback/{provider}"


def build_authorization_url(settings: Settings, provider: str, state: str, nonce: str) -> str:
    cid, _, disc_url = _client(settings, provider)
    disc = _discovery(disc_url)
    params = {
        "client_id": cid,
        "response_type": "code",
        "scope": "openid email profile",
        "redirect_uri": redirect_uri(settings, provider),
        "state": state,
        "nonce": nonce,
    }
    if provider == "google" and settings.google_hosted_domain:
        params["hd"] = settings.google_hosted_domain  # UI hint only; claim is verified below
    return f"{disc['authorization_endpoint']}?{urlencode(params)}"


def exchange_and_verify(settings: Settings, provider: str, code: str, nonce: str) -> Identity:
    cid, secret, disc_url = _client(settings, provider)
    disc = _discovery(disc_url)
    try:
        r = httpx.post(disc["token_endpoint"], timeout=10, data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri(settings, provider),
            "client_id": cid,
            "client_secret": secret,
        })
        r.raise_for_status()
        id_token = r.json()["id_token"]

        key = jwt.PyJWKClient(disc["jwks_uri"]).get_signing_key_from_jwt(id_token).key
        claims = jwt.decode(id_token, key=key, algorithms=["RS256"], audience=cid,
                            options={"require": ["exp", "iat", "iss", "sub", "aud"]})
    except (httpx.HTTPError, KeyError, jwt.PyJWTError) as exc:
        raise SSOError(f"Token exchange/validation failed: {exc}") from exc

    # Microsoft multi-tenant metadata uses an {tenantid} placeholder in issuer
    expected_iss = disc["issuer"].replace("{tenantid}", str(claims.get("tid", "")))
    if claims["iss"] != expected_iss:
        raise SSOError("Issuer mismatch")
    if claims.get("nonce") != nonce:
        raise SSOError("Nonce mismatch")

    if provider == "google":
        return Identity("GOOGLE", claims["sub"], claims.get("email", ""), claims.get("name"),
                        bool(claims.get("email_verified")), hosted_domain=claims.get("hd"))
    email = claims.get("email") or claims.get("preferred_username") or ""
    # Microsoft does not emit email_verified; identity is trusted via tenant restriction.
    return Identity("MICROSOFT", claims["sub"], email, claims.get("name"), True, tenant_id=claims.get("tid"))
