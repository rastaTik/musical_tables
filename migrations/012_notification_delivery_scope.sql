ALTER TABLE notification_jobs ADD COLUMN delivery_scope TEXT NOT NULL DEFAULT 'development'
  CHECK(delivery_scope IN ('development','production'));
CREATE INDEX notification_scope_queue ON notification_jobs(delivery_scope,status,next_retry);
