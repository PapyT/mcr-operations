# MCR Operations | Internal MVP

An independently deployable **local/server-hosted MVP** for MULTI-CONCEPT RESOURCES NIG LTD, 7 Orilawe Street, Kollington Road, Alagbado, Lagos.

## What is included

- Refined responsive interface with system-detected dark mode; MCR oil-drop lettermark
- Staff sign-in and individual roles: owner, sales, operations, finance
- Product catalogue for automotive lubricants/fluids only; unit and carton pricing
- Inventory receipt and stock movement ledger
- Walk-in POS with unit/carton checkout, pending transfer/POS confirmation and credit-owner approval
- Customer register and payment balances
- Batch creation, material SKU/quantity list, output, rejection, QC, and approved stock release
- Supplier register, receipts, expenses, reporting CSV, audit entries

## Run locally (Python 3.11+)

```powershell
cd mcr-mvp
python -m pip install -r requirements.txt
$env:MCR_INITIAL_PASSWORD = 'SET-A-STRONG-PRIVATE-PASSWORD-HERE'
python -m uvicorn server:app --host 127.0.0.1 --port 8080
```

Open `http://127.0.0.1:8080`. Initial username: `owner` with the initial password you set in the environment variable. Password must be 12 or more characters. The initial password is only used on first database creation. Additional staff accounts can be created under **Team & Access**.

On Linux/macOS use `export MCR_INITIAL_PASSWORD='...'` before running uvicorn.

Data persists in `mcr.sqlite3` beside the app by default. To choose another secure location, configure `MCR_DB` with an absolute SQLite file path. **Never share the database file or a real password.**

## Validation and operating limits

- Designed for a single privately hosted office installation or testing environment. It **is not a Vercel-ready multi-instance deployment**, because SQLite requires persistent local storage. Cloud deployment should migrate data to managed PostgreSQL, use HTTPS and enforce network security.
- Login uses PBKDF2 password hashes, HttpOnly SameSite cookies, expiry, permission-checked mutation endpoints, SQLite transactions and an audit log. Production deployment still requires vulnerability review, HTTPS termination, regular backups and account recovery procedure.
- Transactions begin **empty**. The UI contains no fabricated company sales. Enter approved company data.
- Manufacturing consumption is tracked via batch material entries (`SKU,quantity` per line). QC approval checks material availability, deducts consumed materials, and adds accepted finished units atomically. It does not define engineering recipes or safety tests; those are company controlled.
- Actual bank transfers/POS receipts are verified by authorized staff **manually**; no banking API is integrated.
- Returns and refunds: back-end includes return requests and owner review. Completed refund disbursement and customer credit note issuance are not yet automated and should be managed under authorized manual controls before production use.
- No spare-parts trading, public storefront, employee attendance or payroll.

## Data safety

Create a secure backup of the SQLite database while the server is stopped or use SQLite's backup API. Restrict database filesystem access. Do not expose `uvicorn` directly to the public internet. For a deployed version, use a managed database and TLS reverse proxy, or Supabase/PostgreSQL with row-level security policies.


## Enterprise interface update (18 October 2026)

The interface uses a self-contained navy, neutral and amber design system, geometric MCR identity, automatic system light/dark mode, reduced-motion support, responsive navigation, keyboard-accessible dialogs, associated form labels and role-aware actions. It includes searchable inventory/customer records, explicit unit/carton pricing, customer debt visibility, year-specific reports, return requests and owner return decisions. No external font service or frontend build step is required.

Return approval does **not** disburse money or automatically restock goods. Returns are quarantined. A return can only be requested against a completed sale. Bank/POS verification, owner credit decisions and QC stock release continue to use server-side transaction rules.

### Regression tests

Install the declared requirements and `httpx` in an isolated Python environment, then run:

```powershell
python -m unittest discover -s tests -v
node tests/test_render.cjs
```

Backend tests use a temporary database and do not modify mcr.sqlite3. Node is optional and used only for the frontend rendering regression suite, not to run the application.

Reporting explicitly identifies its loaded-record scope: the current API returns up to 300 sales, 400 payments and smaller limits for other operational registers. A year filter separates calendar years; it does not remove these limits. Comprehensive lifetime reporting needs server-side aggregation and pagination before production reliance.


## Operations Intern (SIWES)

Owner → Team & Access → Add Operations Intern. Assign an active Owner/Operations supervisor, department and placement dates; choose export permission; set or generate the temporary password. The intern must change it at first login. Placement windows and review access are enforced by the server. Use Intern Reviews for assigned submissions; approval signs off observations without posting official stock or financial transactions.

Startup applies the backed-up, idempotent SIWES migration. Existing staff and business records remain intact. See [the SIWES setup guide](docs/siwes-guide.md) for account management, API contracts, tests and limitations. Run `node tests/test_intern_render.cjs` alongside the existing regression commands. Restart Uvicorn and refresh the browser after installing this source update.


## Editing staff details

Owner → Team & Access → Edit. Regular staff names, usernames, roles and Active/Inactive status can be updated. Intern Edit opens placement management including username and placement dates. Passwords remain unchanged; other edited accounts must sign in again. Reassign unexpired placements before disabling or demoting a supervisor. See docs/staff-editing.md for usage, safeguards and tests. Restart Uvicorn after installing this source update.
