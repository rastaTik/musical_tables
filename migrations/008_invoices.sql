CREATE TABLE invoices (
  id TEXT PRIMARY KEY, number TEXT UNIQUE NOT NULL,
  order_id TEXT NOT NULL REFERENCES orders(id), kind TEXT NOT NULL,
  version INTEGER NOT NULL, revision INTEGER NOT NULL,
  event_id TEXT NOT NULL REFERENCES business_events(id), locale TEXT NOT NULL,
  snapshot TEXT NOT NULL, payment_status TEXT NOT NULL,
  status TEXT NOT NULL, created BIGINT NOT NULL, generated BIGINT,
  checksum TEXT, failure TEXT, claim TEXT, lease_until BIGINT,
  UNIQUE(order_id,version), UNIQUE(event_id,kind)
);
CREATE INDEX invoice_jobs ON invoices(status,created);
CREATE TABLE invoice_documents (
  invoice_id TEXT PRIMARY KEY REFERENCES invoices(id),
  pdf BYTEA NOT NULL
);
CREATE TABLE invoice_receipt_grants (
  invoice_id TEXT PRIMARY KEY REFERENCES invoices(id),
  token_hash TEXT UNIQUE NOT NULL
);
