CREATE TABLE local_smtp_settings (
  id INTEGER PRIMARY KEY CHECK(id=1),
  enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
  sender_name TEXT NOT NULL,
  sender_email TEXT NOT NULL,
  recipient TEXT NOT NULL,
  received INTEGER NOT NULL CHECK(received IN (0,1)),
  deposit INTEGER NOT NULL CHECK(deposit IN (0,1)),
  approval TEXT NOT NULL,
  changed BIGINT NOT NULL
);
INSERT INTO local_smtp_settings VALUES (1,0,'Musical Tables','legacy-sender@example.test','recipient@example.test',1,1,'',0);
CREATE TABLE local_smtp_checkout_tokens (
  token_hash TEXT PRIMARY KEY, approval TEXT NOT NULL, expires BIGINT NOT NULL
);
CREATE TABLE local_smtp_orders (
  order_id TEXT PRIMARY KEY REFERENCES orders(id), approval TEXT NOT NULL
);
CREATE TABLE local_smtp_tests (
  id TEXT PRIMARY KEY, approval TEXT NOT NULL, locale TEXT NOT NULL,
  status TEXT NOT NULL, created BIGINT NOT NULL, failure TEXT NOT NULL
);
