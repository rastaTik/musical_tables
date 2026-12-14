# SQLite to private PostgreSQL and recovery

Use this workflow for synthetic or owner-approved sanitized data in Project 2. The migration utility requires a disposable, standalone SQLite fixture under `var/staging/fixtures` and an explicit empty `staging_*` PostgreSQL database. It refuses the configured or default active SQLite file, hard links, an occupied target, and a PostgreSQL server listening on TCP. It opens the fixture read-only. The operator attests the source is synthetic or sanitized. The tool cannot independently determine whether source records contain real customer data.

## Rehearse and import

Configure the private cluster and staging shell using the staging guide. Generate a new synthetic fixture with the four catering flows, an audited refund, a resend, a sample asset and restricted SMTP test history. The HTTP harness uses a disposable workspace database. The output path must be new. [Staging deployment guide](STAGING_DEPLOYMENT_GUIDE.md)

```sh
umask 077
APP_ENV=development PYTHONPATH=. .venv/bin/python tests/system_http_check.py \
  --fixture-output var/staging/fixtures/rehearsal.sqlite3

.venv/bin/python staging_migrate.py var/staging/fixtures/rehearsal.sqlite3 \
  --synthetic-or-sanitized --dry-run
.venv/bin/python staging_migrate.py var/staging/fixtures/rehearsal.sqlite3 \
  --synthetic-or-sanitized
```

The dry run applies the whole import inside one transaction and rolls it back after comparison. The import performs SQLite integrity and foreign-key checks, confirms migration history against the checked-in files, creates the PostgreSQL schema using those same files, and loads dependent tables in relationship order. It preserves IDs, timestamps, hashes, order snapshots, ledger references, audits, notification history and binary documents. It compares table counts and order-independent row fingerprints, including byte hashes and monetary totals by currency and entry type. PostgreSQL constraints remain enabled. Both stages report counts and aggregate fixture amounts. Use a dedicated empty database for each attempt. No ledger or invoice history is regenerated.

The importer requires exactly one restricted SMTP settings row. It preserves sender and recipient settings, event preferences and timestamps, and sets enablement to off and current approval to empty. The target manifest reflects those two field changes. Past synthetic order markers, checkout-token hashes and test queue rows are retained for traceability. They have no active approval in the destination. SMTP credentials are held outside the database and are outside this import.

If import validation or COPY fails, the target transaction rolls back. Inspect the issue on disposable copies. On a committed but unwanted import, retain the database offline until inspection and use a newly named empty target. The tool has no overwrite option. Staged documents and captured MIME may contain preexisting URLs. The importer preserves the bytes exactly.

For the automated failure and rollback rehearsal, replace the dry-run/import pair with this command on an empty stage. It rejects the active SQLite path, forces a mid-import PostgreSQL type error on a bad fixture copy, verifies rollback, then checks dry-run, import, source immutability and duplicate rejection.

```sh
PYTHONPATH=. .venv/bin/python tests/staging_migration_check.py var/staging/fixtures/rehearsal.sqlite3
```

## Back up and restore

The backup uses a PostgreSQL exported snapshot for both the custom-format dump and the data manifest. The archive and metadata are created with private permissions and must be stored together. The metadata contains a checksum, schema information and row/financial verification information. It does not store the connection URL or signing credentials. The database archive itself can contain private records and local development signing state. Store both files in encrypted access-controlled storage. Configure encryption, retention, offsite copies and operator access before any production use. [PostgreSQL pg_dump](https://www.postgresql.org/docs/17/app-pgdump.html)

```sh
umask 077
mkdir -p var/staging/backups
.venv/bin/python staging_backup.py backup var/staging/backups/rehearsal.dump

# Create a different database on the same private cluster.
PGHOST="$PWD/var/staging/socket" PGPORT=55432 createdb staging_recovery
export DATABASE_URL="host='$PWD/var/staging/socket' port=55432 dbname=staging_recovery user=$(id -un)"
.venv/bin/python staging_backup.py restore var/staging/backups/rehearsal.dump
PYTHONPATH=. .venv/bin/python tests/staging_runtime_check.py
```

Restore only a trusted archive with its original sidecar. The restore refuses the source database name and an occupied target, checks the archive checksum, applies the restore in one transaction, then checks migration versions, validated constraints, financial totals and full table fingerprints. A mismatch during post-restore verification means the target stays offline pending investigation. Recovery uses the new database after verification. Keep the source and backups until the exercise has been signed off. [PostgreSQL pg_restore](https://www.postgresql.org/docs/17/app-pgrestore.html)

The custom dump includes private invoice bytes, uploaded seasonal media, queue/history rows and local email captures. Back up the static assets and image manifest separately with the source checkout, and recover TLS certificates, fonts and environment settings from approved storage. Cluster roles, secret manager values, point-in-time recovery, automated retention and offsite schedules are outside this staging implementation. Set production recovery time and allowable data loss with the owner before selecting those policies.
