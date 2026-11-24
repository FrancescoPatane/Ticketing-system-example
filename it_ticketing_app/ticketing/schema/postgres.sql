-- =====================================================================
-- Internal IT Ticketing System - relational schema proposal (PostgreSQL)
-- Covers SPEC.md v0.1.1 normative content only.
--   Columns marked [PROVISIONAL] are scaffolding for TBD areas and are
--   NOT normative (Ticket field set is an Open Issue).
-- =====================================================================

-- ---------------------------------------------------------------------
-- Organization: exactly one row (TENANT-001, INV-001)
-- ---------------------------------------------------------------------
CREATE TABLE organization (
    id          smallint    PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    name        text        NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);

INSERT INTO organization (id, name) VALUES (1, 'My Organization');

-- ---------------------------------------------------------------------
-- Intake channel: closed reference list (INV-002, INTAKE-006)
-- A lookup table instead of an enum: adding a channel in a future spec
-- revision is an INSERT, not a type migration.
-- ---------------------------------------------------------------------
CREATE TABLE intake_channel (
    code        text PRIMARY KEY,
    description text NOT NULL
);

INSERT INTO intake_channel (code, description) VALUES
    ('WEB_PORTAL', 'Web Portal (INTAKE-001)'),
    ('API',        'Ticket Creation API (INTAKE-002)'),
    ('EMAIL',      'Inbound email-to-ticket (INTAKE-003)');

-- ---------------------------------------------------------------------
-- Requester: identified by email address only.
-- Requester authentication is TBD (AUTH-003), so no credentials or IdP
-- link here. INTAKE-003 makes the email address the identity.
-- ---------------------------------------------------------------------
CREATE TABLE requester (
    id               bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    organization_id  smallint    NOT NULL DEFAULT 1 REFERENCES organization (id),
    email            text        NOT NULL,
    created_at       timestamptz NOT NULL DEFAULT now()
);

-- One Requester per address, case-insensitive
CREATE UNIQUE INDEX ux_requester_email ON requester (lower(email));

-- ---------------------------------------------------------------------
-- Agent: identity resolved from Google / Microsoft OIDC (AUTH-001).
-- (idp, idp_subject) is the stable key; email/name are refreshed from
-- the IdP on each sign-in because the IdP is authoritative for them.
-- No password column by design.
-- ---------------------------------------------------------------------
CREATE TABLE agent (
    id               bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    organization_id  smallint    NOT NULL DEFAULT 1 REFERENCES organization (id),
    idp              text        NOT NULL CHECK (idp IN ('GOOGLE', 'MICROSOFT')),
    idp_subject      text        NOT NULL,          -- OIDC "sub" claim
    email            text        NOT NULL,
    display_name     text,
    first_login_at   timestamptz NOT NULL DEFAULT now(),
    last_login_at    timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ux_agent_idp_subject UNIQUE (idp, idp_subject)
);

-- ---------------------------------------------------------------------
-- Ticket: minimal normative model + provisional content columns.
--   INV-001 -> organization_id NOT NULL, single-valued FK
--   INV-002 -> intake_channel NOT NULL, single-valued FK
--   INTAKE-004 -> no channel-specific columns on this table
-- No status / priority / assignee / SLA columns: lifecycle is an Open Issue.
-- ---------------------------------------------------------------------
CREATE TABLE ticket (
    id               bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    organization_id  smallint    NOT NULL DEFAULT 1 REFERENCES organization (id),
    requester_id     bigint      NOT NULL REFERENCES requester (id),
    intake_channel   text        NOT NULL REFERENCES intake_channel (code),
    subject          text,                          -- [PROVISIONAL]
    description      text,                          -- [PROVISIONAL]
    created_at       timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX ix_ticket_requester  ON ticket (requester_id);
CREATE INDEX ix_ticket_created_at ON ticket (created_at DESC);

-- ---------------------------------------------------------------------
-- Inbound email provenance (1:0..1 with ticket).
-- Kept OUT of ticket so tickets stay channel-equivalent (INTAKE-004).
-- Message-ID / In-Reply-To / References are stored so that the threading
-- decision (INTAKE-005) can be implemented later without data loss.
-- message_id is deliberately NOT unique: duplicate-delivery handling is
-- an Open Issue. Raw MIME is NOT stored: retention is an Open Issue.
-- ---------------------------------------------------------------------
CREATE TABLE inbound_email (
    ticket_id        bigint      PRIMARY KEY REFERENCES ticket (id),
    from_address     text        NOT NULL,          -- as parsed from "From:"
    message_id       text,
    in_reply_to      text,
    references_hdr   text,
    received_at      timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX ix_inbound_email_message_id ON inbound_email (message_id);
