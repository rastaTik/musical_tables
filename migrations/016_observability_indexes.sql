CREATE INDEX invoice_health_generated ON invoices(generated);
CREATE INDEX notification_health_sent ON notification_jobs(delivery_scope,sent);
