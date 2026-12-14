CREATE TABLE order_price_revisions (
  order_id TEXT NOT NULL REFERENCES orders(id), revision INTEGER NOT NULL,
  total BIGINT NOT NULL CHECK(total>0), deposit BIGINT NOT NULL CHECK(deposit>0 AND deposit<=total),
  actor TEXT NOT NULL, reason TEXT NOT NULL, created BIGINT NOT NULL,
  PRIMARY KEY(order_id,revision)
);
CREATE TABLE deposit_settings (
  method TEXT PRIMARY KEY, basis_points INTEGER NOT NULL CHECK(basis_points BETWEEN 1 AND 10000)
);
INSERT INTO deposit_settings VALUES ('online',1000),('cash',3000);
CREATE TABLE payment_attempts (
  id TEXT PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id),
  provider TEXT NOT NULL, purpose TEXT NOT NULL, amount BIGINT NOT NULL CHECK(amount>0),
  currency TEXT NOT NULL, revision INTEGER NOT NULL, session_id TEXT, transaction_id TEXT,
  status TEXT NOT NULL, created BIGINT NOT NULL, modified BIGINT NOT NULL, expires BIGINT NOT NULL,
  failure TEXT NOT NULL, reconciliation TEXT NOT NULL,
  UNIQUE(provider,session_id), UNIQUE(provider,transaction_id)
);
CREATE INDEX payment_attempt_order ON payment_attempts(order_id,created);
CREATE TABLE verified_payment_events (
  provider TEXT NOT NULL, event_id TEXT NOT NULL, kind TEXT NOT NULL,
  attempt_id TEXT, order_reference TEXT, session_id TEXT, transaction_id TEXT,
  purpose TEXT, revision INTEGER, amount BIGINT NOT NULL, currency TEXT NOT NULL,
  occurred BIGINT NOT NULL, processed BIGINT NOT NULL, result TEXT NOT NULL,
  PRIMARY KEY(provider,event_id)
);
CREATE TABLE financial_entries (
  id TEXT PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id),
  attempt_id TEXT REFERENCES payment_attempts(id), provider TEXT NOT NULL,
  reference TEXT NOT NULL, purpose TEXT NOT NULL, kind TEXT NOT NULL,
  amount BIGINT NOT NULL CHECK(amount>0), currency TEXT NOT NULL,
  created BIGINT NOT NULL, original_id TEXT REFERENCES financial_entries(id),
  UNIQUE(provider,reference,kind)
);
CREATE INDEX financial_order ON financial_entries(order_id,created);
CREATE TABLE payment_exceptions (
  id TEXT PRIMARY KEY, provider TEXT NOT NULL, event_id TEXT NOT NULL,
  order_id TEXT REFERENCES orders(id), attempt_id TEXT REFERENCES payment_attempts(id),
  code TEXT NOT NULL, status TEXT NOT NULL, created BIGINT NOT NULL, modified BIGINT NOT NULL,
  UNIQUE(provider,event_id), FOREIGN KEY(provider,event_id) REFERENCES verified_payment_events(provider,event_id)
);
CREATE TABLE business_events (
  id TEXT PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id),
  kind TEXT NOT NULL, data TEXT NOT NULL, created BIGINT NOT NULL
);
CREATE INDEX business_events_order ON business_events(order_id,created);
CREATE TABLE financial_audit (
  id TEXT PRIMARY KEY, actor TEXT NOT NULL, action TEXT NOT NULL,
  order_id TEXT REFERENCES orders(id), exception_id TEXT REFERENCES payment_exceptions(id),
  previous TEXT NOT NULL, current TEXT NOT NULL, reason TEXT NOT NULL, created BIGINT NOT NULL
);
INSERT INTO verified_payment_events
SELECT 'legacy',payments.reference,'legacy_payment_review',NULL,orders.id,NULL,payments.reference,
       'deposit',1,payments.amount,payments.currency,payments.created,payments.created,'legacy_transaction'
FROM payments JOIN orders ON orders.id=payments.order_id WHERE orders.status='payment_review';
INSERT INTO payment_exceptions
SELECT 'legacy:' || event_id,provider,event_id,order_reference,NULL,'legacy_transaction','open',occurred,processed
FROM verified_payment_events WHERE provider='legacy';
