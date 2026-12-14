CREATE TABLE administrator_accounts (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('super_admin','admin','staff')),
    enabled INTEGER NOT NULL CHECK (enabled IN (0,1)),
    created_at BIGINT NOT NULL
);
CREATE TABLE administrator_sessions (
    token_hash TEXT PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES administrator_accounts(id) ON DELETE CASCADE,
    expires_at BIGINT NOT NULL
);
CREATE INDEX administrator_sessions_account ON administrator_sessions(account_id);
CREATE TABLE administrator_resets (
    token_hash TEXT PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES administrator_accounts(id) ON DELETE CASCADE,
    expires_at BIGINT NOT NULL
);
CREATE INDEX administrator_resets_account ON administrator_resets(account_id);
CREATE TABLE administrator_limits (
    bucket TEXT PRIMARY KEY,
    attempts INTEGER NOT NULL,
    expires_at BIGINT NOT NULL
);
