CREATE TABLE IF NOT EXISTS orders (
  id TEXT PRIMARY KEY, token_hash TEXT UNIQUE NOT NULL, locale TEXT NOT NULL,
  flow TEXT NOT NULL, event_date TEXT NOT NULL, status TEXT NOT NULL,
  currency TEXT NOT NULL, total INTEGER NOT NULL CHECK(total > 0),
  deposit INTEGER NOT NULL CHECK(deposit > 0 AND deposit <= total),
  method TEXT NOT NULL, snapshot TEXT NOT NULL,
  created BIGINT NOT NULL, expires BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS order_capacity ON orders(event_date, status, expires);
CREATE TABLE IF NOT EXISTS payments (
  reference TEXT PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id),
  amount INTEGER NOT NULL CHECK(amount > 0), currency TEXT NOT NULL,
  created BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS class_registrations (
  id TEXT PRIMARY KEY, city TEXT NOT NULL, locale TEXT NOT NULL,
  status TEXT NOT NULL, contacts TEXT NOT NULL, created BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS class_capacity ON class_registrations(city, status);
CREATE TABLE IF NOT EXISTS date_overrides (
  event_date TEXT PRIMARY KEY, capacity INTEGER NOT NULL CHECK(capacity >= 0)
);
CREATE TABLE IF NOT EXISTS audits (
  id TEXT PRIMARY KEY, operation TEXT NOT NULL, subject TEXT NOT NULL,
  created BIGINT NOT NULL
);
