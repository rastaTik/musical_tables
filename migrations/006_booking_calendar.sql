CREATE TABLE IF NOT EXISTS calendar_defaults (
  service TEXT PRIMARY KEY,
  capacity INTEGER NOT NULL CHECK(capacity >= 0),
  modified BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS calendar_rules (
  event_date TEXT NOT NULL,
  service TEXT NOT NULL,
  capacity INTEGER CHECK(capacity >= 0),
  closed INTEGER NOT NULL CHECK(closed IN (0,1)),
  reason TEXT NOT NULL,
  message TEXT NOT NULL,
  created BIGINT NOT NULL,
  modified BIGINT NOT NULL,
  PRIMARY KEY (event_date, service)
);
INSERT INTO calendar_defaults VALUES ('all',3,0),('custom',3,0),('boards',3,0),('seasonal',3,0),('weddings',3,0)
ON CONFLICT(service) DO NOTHING;
CREATE TABLE IF NOT EXISTS calendar_fixtures (
  event_date TEXT PRIMARY KEY,
  scenario TEXT NOT NULL
);
