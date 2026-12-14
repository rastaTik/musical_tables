CREATE TABLE IF NOT EXISTS booking_retries (
  key_hash TEXT PRIMARY KEY,
  request_hash TEXT NOT NULL,
  status TEXT NOT NULL,
  order_id TEXT REFERENCES orders(id)
);
