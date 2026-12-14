# Musical Tables

This repository contains a local development application for Los Angeles catering and culinary classes in Los Angeles and Yerevan. The store uses sample prices, service ZIPs, class listings and policies. Development orders persist locally. Keep customer and payment details fictional for testing.

## Run locally

Requires Python 3.11 or later. Install the Argon2id authentication dependency in the project virtual environment.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python server.py
```

Open [Musical Tables](http://127.0.0.1:8000/). The first startup applies SQL migrations to `var/musical-tables.sqlite3`. The server binds to loopback. To use a different port, set both `PORT` and `PUBLIC_URL` to match the same origin.

## Environment

Copy `.env.example` to `.env` and edit as needed. Load it in a shell using `set -a; source .env; set +a` before starting the server, or export the settings directly.

| Variable | Use |
| --- | --- |
| `APP_ENV` | `development` enables local fixtures. Other values disable startup. |
| `PORT` | Local listener port. Default 8000. |
| `PUBLIC_URL` | Exact browser origin for POST checks and Stripe return URLs. Default http://127.0.0.1:8000. |
| `ADMIN_SMTP_HOST`, `ADMIN_SMTP_FROM` | SMTP host and sender required to enable email password reset. |
| `ADMIN_SMTP_PORT`, `ADMIN_SMTP_SECURITY` | Optional port and TLS mode. Defaults to `starttls` on 587. Select `tls` for implicit TLS on 465. |
| `ADMIN_SMTP_USER`, `ADMIN_SMTP_PASSWORD` | Credentials required if the SMTP server requires authentication. |
| `DEFAULT_LOCALE` | `en`, `hy` or `ru`. Default `en`. |
| `SERVICE_ZIPS` | Comma-separated five-digit Los Angeles service ZIP codes. |
| `DATABASE_URL` | Optional PostgreSQL connection URI. |
| `SQLITE_PATH` | Optional development database location. |
| `STRIPE_SECRET_KEY` | Optional Stripe test secret with prefix `sk_test_`. |
| `STRIPE_WEBHOOK_SECRET` | Matching test webhook signing secret with prefix `whsec_`. |

## Database and admin

To try PostgreSQL with an empty development database that you control, create and activate a virtual environment, run `python3 -m pip install -r requirements-postgres.txt`, and set `DATABASE_URL` before startup. The migration runner tracks applied files in `schema_migrations`. SQLite supports the verified local journey. The PostgreSQL adapter and staging workflows are verified against PostgreSQL 17.12. For a private, mocked HTTPS environment, follow the [staging deployment guide](STAGING_DEPLOYMENT_GUIDE.md). For synthetic transfer and backup/restore, use the [database migration guide](DATABASE_MIGRATION_GUIDE.md). Production startup remains disabled.

From the project directory, create the first Super Admin in an interactive terminal.

```sh
.venv/bin/python admin_auth.py bootstrap
```

Enter your own email and a unique password of at least 12 characters at the hidden prompts. The command applies pending migrations and refuses to run once an administrator exists. Run it with the same database configuration as the server. The dashboard is at [http://127.0.0.1:8000/admin](http://127.0.0.1:8000/admin). Sign in at [http://127.0.0.1:8000/admin/login](http://127.0.0.1:8000/admin/login).

Super Admins manage administrator accounts. Admins manage business content and operations. Staff have read-only access to orders, the calendar, and classes. Confirmations and capacity changes require Admin or Super Admin. A capacity of zero blocks new bookings on that date.

Administrator credentials use Argon2id. Sessions expire after eight hours, or 30 days with Remember Me. Session cookies carry the Secure attribute for HTTPS origins. Local loopback HTTP is supported for development. Email reset links expire after 30 minutes and invalidate existing sessions on use. Configure SMTP for email recovery. An operator with console and database access can recover an existing Super Admin using `.venv/bin/python admin_auth.py recover` if email delivery is unavailable. Keep SMTP credentials in an ignored `.env` or an environment secret store.

Migration `004_admin_auth.sql` creates the administrator account, session, recovery and rate-limit tables on server startup or bootstrap. Existing customer and business tables are retained.

## Test Stripe deposits

With both Stripe settings empty the private receipt offers a mock deposit that records a development payment. With both test settings configured the receipt links to Stripe Checkout instead. Forward test `checkout.session.completed` events to `/api/stripe/webhook` and use the forwarding endpoint’s signing secret. Verify that the receipt moves from held to awaiting phone confirmation after the signed event. Initiate Checkout within the first ten minutes of the reservation hold to satisfy Stripe's minimum session expiry window. External Stripe Checkout is awaiting test credentials and end-to-end verification.

## Photos and languages

Originals live in `Photoes/`. Use `IMAGE_MANIFEST.json` to review assignments and provide a confirmed match for wedding, sushi, smoked fish, seasonal and masterclass imagery. Add derivatives to `public/`. Customer text is currently sourced from the public template, the application, and `public/translations.js`. The three locale prefixes are `/hy/`, `/en/`, and `/ru/`.

## Verification and deployment

Run `.venv/bin/python -m unittest discover -s tests -v`. The development HTTP server is for loopback. Deployment requires a production server and real durable integrations. See the implementation status for the release checklist, including outstanding work on email, invoice generation, background jobs and object storage.

## Homepage divisions and Shop

The homepage presents Catering, Classes and Shop in Armenian, English and Russian. Catering and Classes open the existing service and registration pages. Shop opens a branded Coming Soon page at `/hy/shop`, `/en/shop` or `/ru/shop`.

Admin and Super Admin can open [Homepage Admin](http://127.0.0.1:8000/admin/homepage). Use **Homepage divisions** to choose an existing or newly uploaded photo and edit each card's description and button label in all three languages. The Shop photo also appears on its landing page. Use **Homepage announcement** to edit the optional localized bar, then save and open **Preview homepage**. Existing hero settings are retained.

Published, promoted offers appear automatically while orders are open and products and fulfillment dates remain available. The first eligible campaign that allows hero placement takes the hero, including when it is the only offer. Its starting price comes from available catalog variants. Other eligible offers stay featured below, and the evergreen hero leads when no campaign qualifies.

Run `.venv/bin/python homepage_demo.py` and open [the isolated New Year preview](http://127.0.0.1:8021/en/). This seeds a labeled synthetic campaign at USD 185 in `var/homepage-redesign/preview.sqlite3` with mock payments and local email capture. It does not use the regular SQLite database. Screenshot captures are in `var/homepage-redesign/`.

Run the isolated homepage Admin and browser regression on macOS with `APP_ENV=development PYTHONPATH=. .venv/bin/python tests/homepage_check.py`. It uses the system Swift compiler and WebKit, a loopback server and a temporary SQLite database.

## Seasonal Offers Admin

Open [Seasonal Offers Admin](http://127.0.0.1:8000/admin/seasonal) as Admin or Super Admin. The dashboard shows effective status, scheduled display dates, catalog price ranges and the live Homepage Hero assignment. Use search and status filters to find an existing offer. Duplicate creates a new draft. Unpublish moves an offer back to drafts with the same identifier and historical references.

For a normal offer, choose or upload a photograph, complete the title and description in Armenian, English and Russian, add products with USD prices, and set the display and fulfillment dates. Choose Homepage visibility and publish. For a new draft with no ordering window, the display dates are proposed for ordering. Dates use Los Angeles time.

Save Draft accepts incomplete work. Preview opens the Homepage treatment in a separate protected browser tab and leaves the public offer unchanged. Advanced Settings holds separate order dates, priority, hero and mobile photographs, crop positions, localized hero copy and CTA overrides, plus independent placement controls. The standard flow uses the campaign photo and copy automatically.

Restart an existing local Python server to load the updated routes. No schema migration is required. On macOS, run the isolated WebKit workflow with `APP_ENV=development PYTHONPATH=. .venv/bin/python tests/seasonal_admin_check.py`.

## Catering calendar

Sign in and open [Admin Calendar](http://127.0.0.1:8000/admin/calendar). The month and date picker use Los Angeles time. Filter by **All services** to edit shared limits or by one catering service to edit its rules. Staff can review calendar entries and reservation counts.

- Select a date to review its reservations. Enter a start date for one day, add an end date for an inclusive range, or check separate dates in the displayed month. Choose **Block selected dates** or **Reopen selected dates** and confirm. Blocking dates with active orders or holds requires acknowledging their review. Internal reasons stay in Admin. Use a customer message field to publish a message in that language.
- Change a row under **Default daily capacities** to set the baseline for the shared calendar or a service. Select a date and use **Date capacity** to override the selected scope for that day. Clear that field and save to restore its default. Reopening a date removes the manual closure. The limits and fulfillment rules still apply.
- Customer dates are available in [Custom Catering](http://127.0.0.1:8000/en/catering/build-your-menu), [Wedding Catering](http://127.0.0.1:8000/en/weddings), and the [cart](http://127.0.0.1:8000/en/cart) and [checkout](http://127.0.0.1:8000/en/checkout) for [Signature Boards](http://127.0.0.1:8000/en/signature-boards) and [Seasonal Offers](http://127.0.0.1:8000/en/seasonal). The seasonal page shows the fulfillment dates of published campaigns.
- Run `.venv/bin/python calendar_demo.py` to install labeled examples in unused dates on local development SQLite. It includes synthetic verified mock deposits for the partially and fully booked examples. Re-running reports the existing fixtures.

## Order state and payment reconciliation

Sign in as Admin or Super Admin and open [Payment reconciliation](http://127.0.0.1:8000/admin/payments/reconciliation). Staff retain order visibility and cannot view the reconciliation queue or post financial actions. The default online and cash-on-delivery deposit rates are 1,000 and 3,000 basis points. Changes apply to newly priced orders. Booked totals and deposits stay fixed until an authorized, reasoned revision.

- **Order.** Order creation records `order_created` and enters `held` (awaiting deposit). A reconciled deposit enters `awaiting_confirmation`. Admin can then confirm and advance through `preparing`, `ready`, `delivered` and `completed`. Supported active states can be cancelled. `payment_review` releases the slot and keeps the order visible. Retrying a reservation exception rechecks the fulfillment rules and capacity before reinstating it.
- **Booking.** A live hold is temporarily held. Orders awaiting phone confirmation through ready are reserved. Delivered and completed are fulfilled and still count in the daily calendar. Closed dates prevent new reservations and do not erase established reservations. Expired holds and cancelled or review-only orders release capacity.
- **Payment.** The ledger derives received funds, refunds and the outstanding amount in integer minor units. Separate states cover unpaid, pending, failed, deposit paid, online/cash balance due, paid in full, partial/full refund and review. The original order row and previous ledger entries remain unchanged by price revisions.
- **Attempts and webhooks.** The deposit, additional deposit and balance each use a server-priced attempt with its own ID and revision. Concurrent checkout clicks reuse the active attempt. Stripe test Checkout uses the attempt as its idempotency key and makes the external call outside the booking write lock. An uncertain response can be retried using the same key. A signed webhook matches the stored provider, order, purpose, revision and session. Event IDs and settled payment references are deduplicated independently. Authenticated exceptions are retained, including unknown events, and never grant capacity by themselves. A hosted session can outlive the local hold, in which case any late settlement enters review if it cannot be safely applied.
- **Admin reconciliation.** Admin and Super Admin can review or escalate a row, retry a supported reservation exception, or link a verified event to an independently matching attempt and Checkout session. Linking cannot change the authenticated amount, currency or order. Record a cash-on-delivery balance only when the order is ready or fulfilled and cash was actually received. A refund entry requires an original payment, a unique external settlement reference, an amount within the unrefunded payment and an attestation that the refund settled. These actions record the admin and reason. Refund entries record completed external actions and do not call a provider.
- **Future consumers.** `business_events` is appended in the same transaction as the business change. Use its stable event ID as the deduplication key for each invoice, notification or tracking consumer. The records include order creation, verified deposits and balances, reservation and admin confirmation, full payment, price revision, status change, cancellation, refund and payment exception. Future consumers still need checkpoints and retries. Customer receipts render current states on refresh without exposing provider references or internal notes.

Migration `007_payment_reconciliation.sql` creates the attempt, event, ledger, revision, settings and audit tables. Legacy payments remain readable and existing paid-review orders enter the queue. Hosted Stripe Checkout, provider refund verification and PostgreSQL remain unverified. There is no live settlement, automatic refund, scheduled provider reconciliation worker, PDF generation, customer email or continuous tracking in this phase.

## Automated invoice PDFs

The local server starts the invoice worker after applying migration `008_invoices.sql`. Install `requirements.txt` for ReportLab and `requirements-test.txt` for PDF text extraction in the regression suite. The worker claims persisted jobs and renders PDFs outside the financial write transaction. A crashed worker's job can be reclaimed after its lease expires. Admin can retry a failed build without changing its number, version or snapshot.

- Open [Admin Invoices](http://127.0.0.1:8000/admin/invoices) as Admin or Super Admin. Search by invoice number or order reference. Filters include type, status, payment status and issue date in Los Angeles time. The invoice detail page links to the order, earlier versions, PDF and failure retry where applicable. Staff cannot access invoice documents or actions.
- Customers open their existing private receipt link and select **Download latest invoice** or a historical version. Downloads require a receipt token that belongs to the order or an authorized Admin session. The PDF language is the immutable booking language. Browser language changes translate the receipt controls.
- Configure `INVOICE_FONT_PATH` with a Unicode TrueType font that covers Armenian, Cyrillic and Latin when the system defaults are unavailable. The renderer checks standard DejaVu Sans and macOS Arial Unicode paths. Configure an approved PNG/JPEG with `INVOICE_LOGO_PATH` and approved business contact text with `INVOICE_BUSINESS_CONTACT`. The default document uses the wordmark and omits undocumented contact details.
- To include a private receipt link in new PDFs, configure an approved HTTPS `INVOICE_PUBLIC_URL` and a random `INVOICE_LINK_SECRET` of at least 32 characters. The worker stores only the generated token hash in its grant table. Old PDF links remain valid under the same bearer-link model as existing order receipts. Local development URLs are omitted.
- The worker saves PDFs in private database storage with their SHA-256 checksum. Financial snapshots are taken at event time, and issued documents are immutable. Existing events from before migration 008 are not replayed from current figures. Later qualifying events on existing orders generate new documents. Price-only revisions preserve booked items and show an explicit adjustment. The existing order editor has no line-item revision workflow.
- `invoice_generated` is emitted only after the PDF and checksum are stored, with a deduplicated ID and an internal access reference for an email consumer. Email delivery, production invoice setup and continuous tracking remain outside this phase. All development documents carry a test marking and a TEST invoice number.

## Customer notifications and development mailbox

Start the local preview with `.venv/bin/python server.py`. Migration `009_customer_notifications.sql` is additive and the server starts the notification worker automatically. Admin and Super Admin can open [Notifications](http://127.0.0.1:8000/admin/notifications) and the [development mailbox](http://127.0.0.1:8000/admin/notifications/mailbox). In the mailbox, open a subject to see the actual HTML, plain text, captured `.eml`, invoice and attempt history. The Admin order page links to the same history. The mailbox stores genuine MIME messages locally. It makes no SMTP connection in development.

To observe a failure on a pending local job, start the server with `CUSTOMER_MAIL_WORKER=0`, open the job and choose **Simulate next delivery failure** with a reason. Run `.venv/bin/python -m notifications --once` with the same `SQLITE_PATH`, `PUBLIC_URL` and `CUSTOMER_PUBLIC_URL` as the preview. The next job attempt is recorded under **Retry scheduled**. Wait for backoff or choose **Retry** to make it due immediately, then run the worker again. Omit `--once` for a standalone local worker that keeps polling.

Normal capture queues **Order received** immediately. Verified deposits, confirmations, price changes and refunds wait for their exact generated invoice. Deposit mail includes the telephone-confirmation notice. Confirmation mail includes the final invoice and, where the receipt can accept an online balance, links to its payment form. Full settlement waits for the paid invoice and a balance/review check at delivery. Fulfilment and cancellation notices come from their recorded transitions. Earlier events from before migration 009 are not replayed.

Every job has a durable event/invoice reference, fixed language, recipient, subject and rendering snapshot. Workers claim jobs under a short SQLite transaction. A failed connection or explicit temporary SMTP rejection retries with exponential backoff up to the limit. A crash before dispatch is recoverable. A lost SMTP response after dispatch or a crash after dispatch goes to **Outcome uncertain**, with no automatic repeat. Check the provider log using the stable Message-ID before confirming acceptance or approving a retry. The default automated retry budget is five attempts. It can be configured for new jobs. Retry and deliberate resend require a reason, and resend creates a separate audited job with a new Message-ID. A sent status denotes transport acceptance, not delivery or a read receipt.

### Mail configuration

- `CUSTOMER_PUBLIC_URL` defaults to `PUBLIC_URL`. For development use a loopback HTTP or HTTPS origin matching the running site. Production needs an approved HTTPS public hostname and a random `CUSTOMER_LINK_SECRET` of at least 32 characters. Existing order receipt authorization checks the email grant hash. The local mailbox uses a persistent local signing key. A copied mailbox database contains private messages and must be protected.
- SMTP settings are `CUSTOMER_SMTP_HOST`, `CUSTOMER_SMTP_PORT`, `CUSTOMER_SMTP_USER`, `CUSTOMER_SMTP_PASSWORD`, `CUSTOMER_SMTP_SECURITY` (`starttls` or `tls`), `CUSTOMER_SMTP_FROM`, `CUSTOMER_SMTP_NAME`, `CUSTOMER_SMTP_REPLY_TO`, and `CUSTOMER_SMTP_TIMEOUT`. The transport uses certificate verification and defaults to port 587 for STARTTLS or 465 for implicit TLS. Set the approved business contact via `INVOICE_BUSINESS_CONTACT`. Store credentials in the runtime environment.
- `CUSTOMER_PDF_MAX_BYTES` is the approximate encoded attachment budget. Larger invoices use the authorized invoice URL. A missing or corrupt PDF retries without sending an incomplete notification. Actual provider limits and sender/domain approval remain release requirements.
- Both `CUSTOMER_SMTP_ENABLED=1` and `CUSTOMER_SMTP_APPROVED=1` are required for a future approved production runtime. The existing production startup guard remains in place. See [EMAIL_DEPLOYMENT_GUIDE.md](EMAIL_DEPLOYMENT_GUIDE.md) for setup and staging steps. The local mode always captures to SQLite regardless of SMTP settings. The standalone worker is development-only. Administrator reset mail retains its separate `ADMIN_SMTP_*` settings.

### Isolated demonstration

The sample mailbox uses `var/notification-demo/site.sqlite3` on [port 8012](http://127.0.0.1:8012/admin/notifications/mailbox). Sign in with the synthetic account `demo-admin@example.test` and password `local-demo-notify-2026`. Sample HTML, plain text and MIME files are in `var/notification-samples/`. The linked orders and attachments belong only to this demonstration. To reopen it if stopped, run from the project root:

```sh
APP_ENV=development PORT=8012 PUBLIC_URL=http://127.0.0.1:8012 \
CUSTOMER_PUBLIC_URL=http://127.0.0.1:8012 STRIPE_SECRET_KEY= STRIPE_WEBHOOK_SECRET= \
SQLITE_PATH="$PWD/var/notification-demo/site.sqlite3" .venv/bin/python server.py
```

## Private order portal

Existing checkout, invoice and email links open the portal without an account. The open page checks for changes every four seconds while visible. It resumes after tab activation or reconnecting and compares the current persisted view with its last revision. The customer sees the last successful synchronization time. Test payment actions use the existing receipt authorization and are clearly labeled.

Admins and Super Admins can rotate or revoke private links from Admin Order Details. Either action invalidates all previously issued order, email and invoice access links for that order. Rotation displays the replacement only when it is created. Internal notes stay in Admin, while explicit customer updates and requests appear in portal activity. Older bookings retain the item language recorded at checkout where translated names were not stored. The local request limit is per server process and IP.

The isolated tracking demonstration runs on port `8013` with `var/portal-demo/site.sqlite3`. The demo account is `tracking-admin@example.test` with password `local-tracking-demo-2026`. Open the same test order in separate Admin and customer windows. Confirm it, then use the available fulfillment actions with a reason. Timing and screenshots are recorded in IMPLEMENTATION_STATUS.md. An isolated order can be restarted with:

```sh
APP_ENV=development PORT=8013 PUBLIC_URL=http://127.0.0.1:8013 \
CUSTOMER_PUBLIC_URL=http://127.0.0.1:8013 STRIPE_SECRET_KEY= STRIPE_WEBHOOK_SECRET= \
SQLITE_PATH="$PWD/var/portal-demo/site.sqlite3" .venv/bin/python server.py
```

## Business management

Admin and Super Admin can open [Business Dashboard](http://127.0.0.1:8000/admin/business), [Analytics](http://127.0.0.1:8000/admin/analytics), [Customers](http://127.0.0.1:8000/admin/customers), and [Financial Overview](http://127.0.0.1:8000/admin/payments/overview). The [payments reconciliation queue](http://127.0.0.1:8000/admin/payments/reconciliation) retains its existing workflows.

Reporting windows include both dates in Los Angeles time. For transactions, the underlying filter ends at the next local midnight and handles daylight saving transitions. Orders use creation dates with current status and pricing. Verified payments and refunds use their ledger dates. Collectible balances exclude unpaid holds and cancellations and account for lifetime net USD payments. Recorded test payments are included in the ledger but separated from recorded cash. Service counts include mixed orders in both services, and financial value is allocated across their line subtotals. CSV money columns use integer minor units and neutralize formula prefixes in text cells.

Each unlinked order starts as its own customer profile. After verifying identity and the order association, an administrator can use **Link order** with the matching order reference and a reason. The administrator can reverse that link. Contact details from the most recent associated order are shown in the profile, and the original order snapshots remain intact. Profile notes are visible only in the Admin customer area. Shared names, phone numbers or email addresses never cause automatic merging.
