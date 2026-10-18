# Operations Intern (SIWES) — setup and implementation

Implemented in the existing MCR Operations MVP on 18 October 2026. This is a real authenticated role, database-backed submission workflow and assigned-supervisor review interface. No separate application or production deployment was created.

## Start using the feature

Restart the current local Uvicorn server so it loads the updated Python routes, then refresh the browser:

```powershell
cd "C:\Users\Papy T\Downloads\MCR_Operations_MVP_v1\mcr-mvp"
python -m uvicorn server:app --host 127.0.0.1 --port 8080
```

If that server is already running, stop it with Ctrl+C before running the command. Open http://127.0.0.1:8080. Existing staff credentials are unchanged. This feature was not applied to the different Downloads/mcr-mvp folder.

## Create the first Operations Intern account

1. Sign in with an existing Owner account and open **Team & Access**.
2. Select **Add Operations Intern**.
3. Enter full name, unique username, optional email, department (Operations or Analytic & Statistical), an active Owner/Operations supervisor, placement start/end dates and status.
4. Choose whether to allow the intern to export their own activity. Export is disabled by default.
5. Leave Temporary password blank to generate a cryptographically random password, or enter a private 12–256-character password.
6. Create the account. The username and temporary password are shown once in a dialog. Share privately with the intern; plaintext passwords are not saved to the database, audit log or browser storage.
7. The intern signs in using their individual account. Their first screen requires a new personal password. They must then sign in again with that password before accessing the workspace.

No intern accounts or submissions were automatically created in the live database. Browser/test accounts exist only in disposable test databases.

## Daily use

The intern receives **Overview**, **Inventory Observations**, **Production Records**, **Goods Received**, **Sales Analytics**, **Activity Log** and **My Submissions**. They can save physical counts, delivery observations, production/material observations, packaging quantities, learning/activity notes and daily/weekly reports as drafts. Counts capture a server-side stock snapshot and discrepancy. A weekly report covers up to seven days within the placement. Activities cannot be future-dated or outside the placement.

Save a draft, check its details and select Submit. Submitted records are locked against editing. Returned records can be edited and resubmitted. Approved and Rejected records are terminal. The activity page includes weekly record counts; authorized exports include the intern's own records only.

**Sales Analytics** contains completed-sale transaction counts, monthly base-unit quantities and category quantities. It does not expose prices, costs, customer records, customer identities, balances, payments or owner/finance dashboards. Product information excludes selling prices and costs. Batch information excludes confidential notes and financial fields.

## Supervisor review

Active Operations staff receive **Intern Reviews** for their assigned interns only. Owners can review all interns. Filters support intern, activity date range, record type and status. Unsubmitted drafts are not included in the supervisor queue.

A supervisor may start a review, approve, return or reject a Submitted/Under Review record. Approval, return and rejection require feedback. Every submission/review preserves reviewer identity, revision, timestamp and a frozen copy of the record body/title. Corrected records retain previous review comments and snapshots. Revision checks reject stale updates; repeated decisions cannot produce duplicate approvals. Interns cannot review any submission, including their own.

**Approvals sign off observations only.** They do not create stock receipts, inventory adjustments, production batches, material deductions, QC releases, payments, credit approvals or refunds. Authorized staff continue to post official transactions through the existing receiving, production and finance workflows. This deliberately avoids double posting from an intern observation and a staff transaction.

Supervisors can export only Approved reports within their authorized assignment scope. Queue updates appear on navigation/filter refresh; there are no email or push notifications.

## Placement and password management

Use **Manage placement** to update department, email, supervisor, dates, status or export permission. An end date is inclusive in **Africa/Lagos** time. Login and every authenticated API request check active status and the placement date window. Future placements cannot log in before their start. Expired, manually Expired, suspended or deactivated placements cannot access APIs, including through an existing cookie.

Extending a placement and setting it Active restores eligibility. Placement changes revoke current sessions so updated permissions take effect immediately. Suspending/deactivating a supervisor blocks that staff account; an Owner can reassign the intern to another active supervisor. Existing review history remains intact after reassignment.

Owner-only **Reset password** creates or accepts a temporary password, revokes the target's sessions and requires a new password at next login. It does not activate suspended/expired placements or change the user's role. Every staff member can change their own password using **Change password** at the bottom of the navigation, confirming their current password. Password changes revoke all that user's sessions and require sign-in again.

## Database migration

Version: `2026-10-siwes-v1`, recorded in `schema_migrations`.

The migration is implemented in `interns.migrate()` and runs idempotently during startup. It extends the users CHECK constraint to admit the internal role `intern`, preserves existing user IDs/password hashes and every referencing business row, and adds `users.must_change_password` with default 0 for existing accounts.

New tables:
- `intern_profiles`: current placement/assignment, optional email, department, supervisor, start/end, status and export permission; references existing users.
- `intern_submissions`: the reusable draft/activity/report model, author, type, date, validated JSON body, state, revision and lifecycle timestamps.
- `intern_reviews`: append-only submission/review history, staff identity, decision, feedback, revision, timestamp and immutable body/title snapshots.
- `schema_migrations`: applied version and timestamp.

Indexes cover supervisor assignments, submission queues and history. Foreign-key checks run after the users-table rebuild. SQLite's CHECK constraint requires a table rebuild for the role change; it is not implemented by overwriting business tables or creating a parallel identity store. Fresh installations use the extended schema directly.

The migration has already been applied to the existing local live database. A verified pre-migration backup was saved in the application's backups folder and copied into this chat's outputs. All original rows/columns were compared before and after. The five existing accounts, 216 sales, 212 payments, 11 products, 53 batches and 655 stock movements were unchanged. No credentials or active staff permissions were reset by this migration.

## API and authorization

- `POST /api/password/change`: authenticated personal password change; available during the first-login gate; verifies the current password and revokes all sessions.
- `GET /api/intern/state`: permitted product/stock/batch information, quantity-only analytics, own/assigned placements and permission-filtered submissions/history. Interns cannot read `/api/state`.
- `POST /api/intern/action`: create/update/submit for interns; review for Owner/assigned Operations supervisors. Author identity comes from the server session. Record types, fields, quantities, dates, ownership, assignment, revision and transitions are validated server-side.
- `GET /api/intern/export`: own rows only when export is enabled; assigned Approved rows for supervisors; filtered Approved rows for Owner. CSV formula cells are escaped.
- Existing `POST /api/action` dispatches Owner-only `intern.account.create`, `intern.account.update` and `user.password.reset`. All existing mutation roles remain enforced.

The first-login gate is enforced by backend auth, not only a screen redirect. Interns cannot mutate any existing business workflow, change prices/roles, manage staff, approve QC/credit/refunds, verify payments, or delete completed transactions. Account/profile changes, password changes/resets, draft creation/editing/submission, review decisions and exports are audited without secrets.

## Changed files

| File | Change |
| --- | --- |
| server.py | Extended role schema, startup migration hook, placement/session eligibility, password-change gate, staff-only business state, Owner profile/supervisor metadata and account action dispatch |
| interns.py | Versioned SQLite migration, account lifecycle, validation, redacted state, reusable workflow, snapshots, role/assignment/ownership guards and CSV export |
| static/intern.js | Seven intern pages, overview/progress, operational forms, analytics, reports, supervisor filters/reviews, account forms, one-time password dialog and password forms |
| static/app.js | Role-aware navigation/routing, first-login gate, shared modal hooks, staff administration, per-request refresh ordering and personal password action |
| static/index.html | Ordered loading of the shared intern UI extension |
| static/styles.css | Placement progress, responsive filters, password gate, one-time secret display and shared responsive component refinements |
| tests/test_interns.py | Thirteen SIWES/security/lifecycle scenarios and one legacy migration scenario |
| tests/test_intern_render.cjs | Intern and administrator rendering, redaction/escaping and password-gate checks |
| tests/test_render.cjs | Existing role render suite updated to load the integrated extension |
| migrations/2026-10-siwes-v1.md | Migration and preservation record |
| docs/siwes-guide.md | This setup, architecture, validation and limitations guide |
| README.md | Feature entry and test instructions |

## Validation results

- **24 backend tests passed:** 14 SIWES/migration scenarios plus all 10 existing business regressions. Coverage includes Owner account creation, generated/reset passwords, forced changes, placement windows and session revocation, financial redaction, forbidden business mutations, record ownership, assigned-supervisor/reassignment guards, every record type, return/correct/resubmit history with frozen snapshots, duplicate/stale approvals, export authorization and CSV safety, audit entries, malformed requests, migration idempotency and original sales/payment/stock/QC rules.
- **142 Node rendering checks passed:** 120 existing-role/screen/dialog checks and 22 SIWES page/dialog checks. JavaScript syntax checks passed.
- **27 browser layout checks passed:** all seven intern pages plus Staff Administration and Intern Reviews at 320px, 768px and 1440px; no page-wide horizontal overflow. Tables scroll inside their panels.
- Browser verified the first-login password gate, routing to the dedicated dashboard, draft creation and submission, supervisor return with feedback, correction/resubmission, supervisor approval, Staff Administration forms and placement control hydration. Personal password-change behavior was verified through the real API in the isolated fixture.
- Browser console had no errors. Tests used the available Chromium-based in-app browser in system dark mode. Existing shared light/dark tokens and reduced-motion/focus rules remain in effect.
- A separate clone of the migrated live database passed existing Owner, Sales, Operations and Finance login/state checks using their unchanged credentials. Smoke tests did not create sessions or business transactions in the live database.

To rerun from the application directory:

```powershell
python -m pip install -r requirements-test.txt
python -m unittest discover -s tests -v
node tests/test_render.cjs
node tests/test_intern_render.cjs
```

No new application runtime dependencies were added. Test runtime: Python 3.14, FastAPI 0.118.0, Uvicorn 0.37.0 and httpx 0.28.1. All test credentials and accounts are disposable fixtures, not live credentials.

## Known limitations

- Sign-off is observational; it never posts official inventory or production. Staff must use the existing official workflows for business postings.
- No email invitation, reset-link delivery, push notification, attachment upload or SIWES institution-specific signed logbook/PDF template is included. A supervisor uses the in-app review queue; reports export as CSV.
- Review assignments use the current supervisor. Historical reviewer snapshots/audits remain available to the intern and Owner; former supervisors lose access after reassignment.
- The workspace returns complete authorized submission history without pagination, and history lookup is per submission. This is appropriate for the current small MVP but should be paginated/batched before large multi-year placement volumes.
- Safari, Firefox, physical devices, formal screen-reader/axe testing and load/security penetration testing were not run. Existing SQLite single-installation, backup/HTTPS, authentication-rate-limit and broader production-hardening limitations remain.
- No production hosting or deployment was performed. Restart the local server to load the feature.
