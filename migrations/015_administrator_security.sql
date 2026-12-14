ALTER TABLE administrator_sessions ADD COLUMN session_ref TEXT;
ALTER TABLE administrator_sessions ADD COLUMN issued_at BIGINT;
ALTER TABLE administrator_sessions ADD COLUMN last_seen BIGINT;
ALTER TABLE administrator_sessions ADD COLUMN authenticated_at BIGINT;
ALTER TABLE administrator_sessions ADD COLUMN remembered INTEGER NOT NULL DEFAULT 0 CHECK(remembered IN (0,1));
CREATE UNIQUE INDEX administrator_session_ref ON administrator_sessions(session_ref);

CREATE TABLE administrator_mfa (
    account_id TEXT PRIMARY KEY REFERENCES administrator_accounts(id) ON DELETE CASCADE,
    encrypted_seed TEXT NOT NULL,
    last_step BIGINT NOT NULL
);
CREATE TABLE administrator_mfa_pending (
    account_id TEXT PRIMARY KEY REFERENCES administrator_accounts(id) ON DELETE CASCADE,
    session_ref TEXT NOT NULL,
    encrypted_seed TEXT NOT NULL,
    expires_at BIGINT NOT NULL
);
CREATE TABLE administrator_recovery_codes (
    code_hash TEXT PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES administrator_accounts(id) ON DELETE CASCADE
);
CREATE INDEX administrator_recovery_account ON administrator_recovery_codes(account_id);
CREATE TABLE administrator_security_events (
    id TEXT PRIMARY KEY,
    account_id TEXT REFERENCES administrator_accounts(id) ON DELETE SET NULL,
    event TEXT NOT NULL,
    created_at BIGINT NOT NULL
);
CREATE INDEX administrator_security_activity ON administrator_security_events(account_id,created_at);
