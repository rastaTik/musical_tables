ALTER TABLE booking_retries ADD COLUMN browser_hash TEXT;
ALTER TABLE booking_retries ADD COLUMN attempt TEXT;
ALTER TABLE booking_retries ADD COLUMN expires BIGINT;
ALTER TABLE booking_retries ADD COLUMN active INTEGER CHECK(active IN (0,1));
CREATE UNIQUE INDEX checkout_active_browser ON booking_retries(browser_hash) WHERE active=1;
CREATE INDEX checkout_browser_orders ON booking_retries(browser_hash,order_id);
CREATE INDEX checkout_attempt_expiry ON booking_retries(expires);
