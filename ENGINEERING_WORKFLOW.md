# Local engineering workflow

## Verified environment

Use **CPython 3.14.10**, **PostgreSQL 17** with native tools, Git and OpenSSL. Phase 2 was exercised on macOS arm64 with SQLite 3.54.1 (bundled with the isolated Python) and PostgreSQL 17.12. SQLite 3.50.4 was used for the earlier local baseline and is the verification minimum. Packages are hash-locked wheels for CPython 3.14. Other platforms with compatible wheels are candidates until their full gate passes. macOS Keychain remains local to the approved owner test workflow. The gate uses synthetic data and mocked credentials or mail capture.

Provision an independent interpreter, then create and populate an isolated virtual environment from the repository root. The runtime lock covers the app. The CI lock includes runtime, PostgreSQL and test packages. The tooling lock pins pip. No existing environment needs to be replaced.

```sh
python3.14 -m venv /tmp/mt-verification-venv
ci_python=/tmp/mt-verification-venv/bin/python
"$ci_python" -m pip --isolated --disable-pip-version-check install --force-reinstall --require-hashes --only-binary=:all: -r locks/tooling.txt
"$ci_python" -m pip --isolated --disable-pip-version-check install --require-hashes --only-binary=:all: -r locks/ci.txt
"$ci_python" tools/verify.py --pg-bin /path/to/postgresql-17/bin
```

The gate checks both the Git index and working tree, migration hashes and Phase 1 migration bytes, installed locks and dependency consistency, and PyPI advisories. It runs both database suites, schema initialization and upgrade, verification of SQLite HTTP and SMTP capture, synthetic PostgreSQL import and fault rollback, archive verification, restore and staging HTTPS. It copies only tracked files into scratch space and starts a separate PostgreSQL process bound to an owner-only Unix socket. A nonzero exit means the gate failed, including missing prerequisites or unavailable advisory data. The sole verdict is the final complete verification line. The PyPI audit uses public versioned GET endpoints and the gate is designed for an environment without deployment credentials. [PyPI JSON API](https://docs.pypi.org/api/json/)

## Branches, review and checkpoints

- Start from `main` and create a scoped branch such as `fix/migration-integrity`. Stage explicit paths. Review both the diff and the staged inventory before committing.
- Use concise imperative commit messages and keep business changes separate from operational tooling. Use a second reviewer for migration, credential, payment and delivery changes before accepting a future shared release. Record the full gate result in the acceptance report.
- Use immutable annotated tags for verified phase checkpoints. Keep `phase-1` available in the working repository because the gate compares the baseline SQL files against it. Protect stable tags and reviewed migration hashes if a private remote is later approved.
- The future workflow in [tools/private-ci.yml](tools/private-ci.yml) is a template. Move it into the platform’s workflow directory only during approved private repository setup. Use a dedicated disposable runner and configure the approved verification Python and PostgreSQL binaries. Retain full history and tags. No workflow provider is active.

## Migration integrity and compatibility

Runtime migration discovery verifies SQL against [checksums.json](migrations/checksums.json) before applying or declaring readiness. Do not edit old SQL or rebaseline a failing hash. Add a new numbered SQL file, extend the manifest and verify both fresh and upgrade paths. Git and the Phase 1 tag protect against an accidental change to both a historical SQL file and its hash. This is source integrity. Existing database migration rows retain version names and are not rewritten.

The historical local migration 013 remains byte-intact and ignored because its original seed embeds a private owner address. The tracked 013 variant has the same version, schema and disabled default, with a reserved test-domain seed. If both files exist, the verifier checks both and uses the unchanged local file. The existing local SMTP allowlist is stored in an ignored owner-only configuration file under `var/phase02-private/`. A source-only checkout uses fixture defaults. The existing workstation keeps the original owner allowlist. Private artifacts need separate controlled backup and are excluded from Git.

## Safe rollback

Use `git archive phase-1` or a detached worktree in a disposable directory. Run fresh isolated tests and compare its source before proposing release recovery. The checkpoint archive can build the app with a fresh synthetic database. Local records, originals, credentials and active services are outside the archive. In a future shared branch, land a reviewed source revert rather than rewriting checkpoint history. Verify the resulting code against a disposable database copy at the intended schema version. If new migrations are already applied, check downgrade compatibility and prefer a corrective forward migration. Do not reset the current project or restore an old database over live data.
