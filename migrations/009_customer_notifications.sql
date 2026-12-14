CREATE TABLE notification_jobs (
  id TEXT PRIMARY KEY, event_id TEXT NOT NULL REFERENCES business_events(id),
  order_id TEXT NOT NULL REFERENCES orders(id), invoice_id TEXT REFERENCES invoices(id), invoice_version INTEGER,
  kind TEXT NOT NULL, recipient TEXT NOT NULL, locale TEXT NOT NULL, subject TEXT NOT NULL,
  snapshot TEXT NOT NULL, idempotency_key TEXT UNIQUE NOT NULL, resend_of TEXT REFERENCES notification_jobs(id),
  status TEXT NOT NULL, attempts INTEGER NOT NULL, max_attempts INTEGER NOT NULL,
  next_retry BIGINT NOT NULL, created BIGINT NOT NULL, last_attempt BIGINT, sent BIGINT,
  claim TEXT, lease_until BIGINT, dispatching INTEGER NOT NULL DEFAULT 0,
  provider_reference TEXT, failure TEXT, attachment_mode TEXT, simulate_failure INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX notification_queue ON notification_jobs(status,next_retry);
CREATE INDEX notification_order ON notification_jobs(order_id,created);
CREATE TABLE notification_attempts (
  id TEXT PRIMARY KEY, job_id TEXT NOT NULL REFERENCES notification_jobs(id),
  started BIGINT NOT NULL, finished BIGINT, outcome TEXT NOT NULL, failure TEXT, plain TEXT, html TEXT
);
CREATE INDEX notification_attempt_job ON notification_attempts(job_id,started);
CREATE TABLE notification_grants (
  token_hash TEXT PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id)
);
CREATE TABLE notification_local_settings (
  id INTEGER PRIMARY KEY, signing_key TEXT NOT NULL
);
CREATE TABLE notification_messages (
  job_id TEXT PRIMARY KEY REFERENCES notification_jobs(id), mime BYTEA NOT NULL
);
