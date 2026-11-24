# Internal IT Ticketing System — prototype (SPEC.md v0.1.1)

FastAPI + SQLite + Jinja2. It implements only the normative content of SPEC.md.
Placeholders needed to make it runnable are marked **[SCAFFOLDING]** in code and listed below.

## Run
```bash
pip install -r requirements.txt
cp .env.example .env    # fill in values, then export them (or use your env loader)
uvicorn app.main:app_factory --factory --reload
pytest -q               # acceptance tests mapped to SPEC.md §7
```

| URL | Who | Requirement |
|---|---|---|
| `GET /` , `POST /tickets` | Requester | INTAKE-001 |
| `POST /api/tickets` (JSON, `X-API-Key`) | API client | INTAKE-002 |
| `POST /inbound/email` (raw MIME, `X-Inbound-Token`) | Mail provider / relay | INTAKE-003 |
| `GET /login`, `/login/{google\|microsoft}`, `/auth/callback/{provider}` | Agent | AUTH-001 |
| `GET /agent/tickets`, `/agent/tickets/{id}` | Agent (SSO only) | AUTH-002, INTAKE-004 |

```bash
curl -X POST localhost:8000/api/tickets -H "X-API-Key: $API_KEY" \
     -H "Content-Type: application/json" \
     -d '{"requester_email":"bob@example.org","subject":"VPN","description":"down"}'

curl -X POST localhost:8000/inbound/email -H "X-Inbound-Token: $INBOUND_EMAIL_TOKEN" \
     -H "Content-Type: message/rfc822" --data-binary @mail.eml
```

## Requirement traceability
| Requirement | Where |
|---|---|
| TENANT-001 / INV-001 | `organization.id CHECK (id = 1)`; `organization_id NOT NULL` FK on every entity |
| INV-002 | `ticket.intake_channel NOT NULL` FK to `intake_channel` |
| AUTH-001 / 002 | `oidc.py` (signature, aud, iss, nonce, state checks); `require_agent` dependency guards every `/agent/*` route |
| INTAKE-001/002/003 | one shared `intake.create_ticket()` called by all three channels |
| INTAKE-004 | no channel-specific columns on `ticket`; one agent template for all tickets |
| INTAKE-006 | no other channels implemented |

## [SCAFFOLDING] — Open Issues NOT decided, only stubbed
| Open Issue | Prototype behaviour (replace when SPEC.md decides) |
|---|---|
| Requester auth (AUTH-003) | Portal is open; Requester types their email. API caller passes `requester_email`. |
| Ticket fields | Only `requester_email` enforced; `subject`/`description` are provisional and optional. |
| Lifecycle / status / assignment / priority | Not implemented. Agents can list and view only. |
| Email threading (INTAKE-005) | Every email creates a new Ticket; Message-ID / In-Reply-To / References kept in `inbound_email`. |
| Email ingestion & failures | Webhook with raw MIME. Missing/invalid From → 422, no Ticket. Duplicates not deduplicated. |
| API auth | Single shared key in `API_KEY`; empty key → API disabled. |
| Agent provisioning / tenant restriction | JIT on first login if email is verified and its domain is in `AGENT_EMAIL_DOMAINS` (empty → nobody). Optional `GOOGLE_HOSTED_DOMAIN`; set `MS_TENANT_ID` to your tenant GUID. |
| Account-active status | Checked at sign-in only; session lasts `SESSION_MAX_AGE` (8h). |
| Notifications, attachments, retention, roles | Not implemented. Raw email is not stored. |

## PostgreSQL
`schema/postgres.sql` is the target schema. The app uses `schema/sqlite.sql` (same model).
To switch, replace `app/db.py` with a psycopg connection and adapt the `?` placeholders and
the `INSERT OR IGNORE` / `ON CONFLICT` statements.
