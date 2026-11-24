-- SQLite equivalent of schema/postgres.sql (used by the prototype app).
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS organization (
    id          INTEGER PRIMARY KEY CHECK (id = 1),
    name        TEXT    NOT NULL,
    created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS intake_channel (
    code        TEXT PRIMARY KEY,
    description TEXT NOT NULL
);

INSERT OR IGNORE INTO intake_channel (code, description) VALUES
    ('WEB_PORTAL', 'Web Portal (INTAKE-001)'),
    ('API',        'Ticket Creation API (INTAKE-002)'),
    ('EMAIL',      'Inbound email-to-ticket (INTAKE-003)');

CREATE TABLE IF NOT EXISTS requester (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    organization_id  INTEGER NOT NULL DEFAULT 1 REFERENCES organization (id),
    email            TEXT    NOT NULL COLLATE NOCASE UNIQUE,
    created_at       TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS agent (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    organization_id  INTEGER NOT NULL DEFAULT 1 REFERENCES organization (id),
    idp              TEXT    NOT NULL CHECK (idp IN ('GOOGLE', 'MICROSOFT')),
    idp_subject      TEXT    NOT NULL,
    email            TEXT    NOT NULL,
    display_name     TEXT,
    first_login_at   TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    last_login_at    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (idp, idp_subject)
);

CREATE TABLE IF NOT EXISTS ticket (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    organization_id  INTEGER NOT NULL DEFAULT 1 REFERENCES organization (id),
    requester_id     INTEGER NOT NULL REFERENCES requester (id),
    intake_channel   TEXT    NOT NULL REFERENCES intake_channel (code),
    subject          TEXT,   -- [PROVISIONAL]
    description      TEXT,   -- [PROVISIONAL]
    created_at       TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS ix_ticket_requester  ON ticket (requester_id);
CREATE INDEX IF NOT EXISTS ix_ticket_created_at ON ticket (created_at DESC);

CREATE TABLE IF NOT EXISTS inbound_email (
    ticket_id        INTEGER PRIMARY KEY REFERENCES ticket (id),
    from_address     TEXT NOT NULL,
    message_id       TEXT,
    in_reply_to      TEXT,
    references_hdr   TEXT,
    received_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS ix_inbound_email_message_id ON inbound_email (message_id);
