CREATE TABLE customer_order_links (
  order_id TEXT PRIMARY KEY REFERENCES orders(id),
  profile_id TEXT NOT NULL REFERENCES orders(id),
  actor TEXT NOT NULL REFERENCES administrator_accounts(id),
  created BIGINT NOT NULL,
  CHECK(order_id<>profile_id)
);
CREATE INDEX customer_order_profile ON customer_order_links(profile_id);
CREATE TABLE customer_notes (
  id TEXT PRIMARY KEY,
  profile_id TEXT NOT NULL REFERENCES orders(id),
  actor TEXT NOT NULL REFERENCES administrator_accounts(id),
  message TEXT NOT NULL,
  created BIGINT NOT NULL
);
CREATE INDEX customer_notes_profile ON customer_notes(profile_id,created);
CREATE INDEX business_orders_created ON orders(created);
CREATE INDEX business_ledger_created ON financial_entries(created);
