CREATE TABLE portal_access (
  order_id TEXT PRIMARY KEY REFERENCES orders(id), generation INTEGER NOT NULL,
  enabled INTEGER NOT NULL CHECK(enabled IN (0,1)), token_hash TEXT UNIQUE
);
ALTER TABLE invoice_receipt_grants ADD COLUMN generation INTEGER NOT NULL DEFAULT 0;
ALTER TABLE notification_grants ADD COLUMN generation INTEGER NOT NULL DEFAULT 0;
CREATE TABLE portal_updates (
  id TEXT PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id), actor TEXT NOT NULL,
  kind TEXT NOT NULL, message TEXT NOT NULL, created BIGINT NOT NULL, position INTEGER NOT NULL, UNIQUE(order_id,position)
);
CREATE INDEX portal_updates_order ON portal_updates(order_id,created);
