# Musical Tables private Customer Beta

## Owner and customer access

This candidate uses the audited working application as its baseline. Customer testers redeem an invitation code, then use the storefront. The dedicated customer administrator redeems an invitation and signs in at `/admin/login` with the **Admin** role. Use `/admin/security` to enroll MFA and retain recovery codes privately. Log out through the Admin Panel. An invitation alone cannot authorize any Admin operation.

The owner creates the initial Super Admin through the operator-only CLI, then creates the customer account in `/admin/accounts` and selects **Admin**. Set the initial password through a private channel and change it at first sign-in through the security controls. Test using the actual customer Admin account. The customer gets the canonical beta URL, invitation and dedicated login. Repository access, Render access, infrastructure settings, SMTP and backups stay with the operators.

Use the homepage, seasonal, boards and class controls for existing editable content. Localized entries retain Armenian, English and Russian fields. The image library is at `/admin/media`. Upload an image, use its filename in the relevant controls, then save or publish. Replace or clear references before removing the obsolete upload. A published offer that requires a primary image must keep a valid replacement. Bundled repository images and archived offers stay protected. Use the normal order, invoice, payment and notification pages for business operations. Payments are simulated.

## Isolated local rehearsal

Use an independent working directory and an installed runtime with the pinned `requirements-beta.txt`. The full regression suite also uses the test dependencies. The following example uses a new owner-only database and a nonoperational loopback TCP port.

```bash
umask 077
beta_disk=$(mktemp -d)
beta_disk=$(cd "$beta_disk" && pwd -P)
invite=$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')
export APP_ENV=customer-beta CUSTOMER_BETA_APPROVED=1 CUSTOMER_BETA_LOCAL=1
export CUSTOMER_BETA_DISK="$beta_disk" SQLITE_PATH="$beta_disk/customer-beta.sqlite3"
export PORT=60824 PUBLIC_URL=http://127.0.0.1:60824
export CUSTOMER_BETA_SESSION_KEY=$(python3 -c 'import secrets; print(secrets.token_hex(32))')
export CUSTOMER_BETA_INVITE_DIGESTS=$(printf '%s' "$invite" | shasum -a 256 | cut -d' ' -f1)
export CUSTOMER_BETA_EXTERNAL_MAIL=0
python3 -m customer_beta initialize
python3 -m admin_auth bootstrap
python3 -m customer_beta serve
```

Redeem the generated code at `http://127.0.0.1:60824/beta-access`. Visit `/admin/login` or `/hy/`, `/en/`, `/ru/`. Keep the temporary environment and code private. For a repeatable synthetic fixture, use `PYTHONPATH=.:tests python3 -B tests/customer_beta_http_check.py` in the development workspace. It creates the account with role `admin`, exercises four purchase flows and starts a second process against the same test disk. It stops and deletes that synthetic runtime afterward.

## Render deployment and acceptance gates

1. Obtain owner approval for a private GitHub beta repository, billed Render service and external URL. Use the checksum-pinned release archive. In a clean checkout use the one-service Blueprint and pin the exact approved commit. The baseline is a Starter web service with a 1 GB disk, approximately USD 7.25/month at published base rates, before workload, workspace or provider charges. A local macOS observation does not establish 512 MB Linux suitability. [Render pricing](https://render.com/pricing) · [Persistent disk behavior](https://render.com/docs/disks)
2. In a separately approved Linux rehearsal, install the pinned dependencies using CPython 3.14.10. Verify both compatibility and memory during overlapping upload, invoice and checkout work. Confirm the service user owns the disk path with mode 0700 and that Render exposes it as a mount checked by the beta entry. Set the exact public HTTPS origin, a random independent 32-byte key as 64 hex digits and comma-separated SHA-256 digests of separately issued random invitation codes. Supply values through Render's secret/environment interface. Keep `CUSTOMER_BETA_LOCAL` absent and external mail off. Observe direct and proxied Host, HTTPS and Origin rejection, cookie flags and noncacheable responses before providing invitations. `/healthz` is a minimal public probe for the platform health checker. No order or admin data is served by it.
3. The database and MFA encryption key must be created once, on the attached disk, with `python -m customer_beta initialize`. If initial provisioning uses a separately approved one-time start command, run `python -m customer_beta initialize && python -m customer_beta serve`, then set the permanent command to `python -m customer_beta serve` before the next deploy. Initialization refuses an existing database. The readiness and customer routes must stay gated throughout provisioning. If disk ownership or initialization is unavailable with this hosting plan, stop and resolve that in the platform rehearsal.
4. In the authorized Render shell run `python -m admin_auth bootstrap` to provision the owner with an interactive password. Create the dedicated customer Admin with the owner account. Confirm the customer's MFA, logout, protected route denials and all business mutations using the customer Admin. Preserve a record of three localized offers or translations and a test upload after logout, application restart and replacement deployment. After redeploy verify the same offer dates, prices, homepage placement, media bytes, existing test invoices, payment records and notification history before handing over access.
5. Verify durable local capture first. External email requires explicit owner approval of the provider, recipients and pilot. Configure the existing customer SMTP variables from `customer-beta.env.example`, including `CUSTOMER_SMTP_ENABLED=1`, `CUSTOMER_SMTP_APPROVED=1`, a valid signing secret, TLS with certificate validation and the exact `CUSTOMER_BETA_RECIPIENTS` allowlist. Enable `CUSTOMER_BETA_EXTERNAL_MAIL=1` only for the approved pilot. Verify receipt, correct locale, `[BETA]` subject, exact PDF attachment, HTTPS portal link, retry behavior and duplicate prevention. The portal link still requires an invitation session. Unapproved recipients are never sent mail.
6. Before the first customer invitation, verify backup and restore. With the hosted environment set, run `python -m beta_backup backup /absolute/new/backup.sqlite3`. Export it encrypted to owner-controlled off-service storage. Preserve the MFA key `admin-mfa.key` separately in secure custody. Verify an isolated cold restore against a new protected beta disk path with `python -m beta_backup restore /absolute/source/backup.sqlite3`, then restore the corresponding MFA key with mode 0600. Keep access secrets outside the source package. Stop serving before recovery. Confirm integrity and reconcile order, invoice, notification, account and image records. For code rollback, redeploy a previously accepted commit only if its schema matches the restored database. Retain the failed disk and logs separately.

**Release state.** The authorized local evidence covers the dedicated Admin role, the invitation boundary, persisted business configuration, upload/replace/remove, four synthetic order lifecycles, mock payments, downloadable invoices, durable captured messages and same-disk process restart. A hosted customer account has not yet been created. Linux runtime compatibility, combined memory on Starter, Render replacement persistence and the approved external SMTP pilot are acceptance blockers. No customer access is issued before independent review and an explicit owner deployment decision.
