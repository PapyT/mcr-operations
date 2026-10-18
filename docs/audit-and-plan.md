# MCR Operations audit and redesign plan

## Current architecture
FastAPI serves a same-origin vanilla JavaScript SPA from static/index.html, static/app.js and static/styles.css. There is no frontend build pipeline. Python sqlite3 uses explicit BEGIN IMMEDIATE transactions, foreign keys and nonnegative stock constraints. mcr.sqlite3 is the live local database; it must not be altered by testing.

Authentication uses PBKDF2 password hashes, hashed cookie sessions, eight-hour expiry and server-side role checks. Roles are owner, sales, operations and finance. State is fetched through GET /api/state; mutations use POST /api/action with action and payload. Other endpoints: GET /, GET /static/{name}, GET /api/session, POST /api/login and POST /api/logout.

## Components and operational contracts
The frontend contains login, sidebar/topbar shell, KPI cards, panels, tables, badges, product tiles, cart, modal form builders and toast feedback. Screens: overview, POS, inventory, production, purchasing, finance, customers, reports and team.

Actions: product.create; customer.create; supplier.create; receipt.create; sale.create; payment.confirm/reject/record; credit.review; batch.create/submit/qc; expense.create; return.create/review; user.create/disable.

Tables: users, sessions, products, customers, suppliers, sales, sale_items, payments, approvals, batches, batch_materials, stock_movements, receipts, expenses, returns and audit. Product prices and monetary amounts are integer naira. Carton quantities expand to base units on the server. Cash sales complete immediately. Transfer/POS sales release stock after verification. Credit sales require owner approval. QC approval consumes materials and releases accepted output atomically. Approved returns remain quarantined and require manual refund handling.

## Findings
- Oversized promotional login and illustrated container do not fit an internal enterprise tool.
- Inconsistent symbol icons, low-contrast small text, unassociated form labels and no modal focus trap.
- Actions appear for roles that cannot execute them. Operations dashboard calculates financial zeros from withheld records.
- Monthly reporting mixes years and hardcodes 2026 in labels.
- Return endpoints lack an interface. Batch output and QC rely on browser prompts.
- API state has record limits; financial totals cannot safely be presented as complete company totals.
- External Google font import conflicts with the self-only content security policy.

## Implementation order
1. Define self-contained typography, navy/neutral/amber color tokens, automatic dark mode, consistent SVG icons, spacing, controls, focus and motion rules.
2. Replace login with compact staff authentication and a geometric MCR monogram with a subtle oil-drop detail.
3. Redesign shell, dashboard, tables, POS, operational forms and empty states across all modules.
4. Add role-aware presentation, year filtering, record-scope disclosures, customer balances, return requests/owner decisions and accessible output/QC forms.
5. Preserve API contracts and database schema. Fix only demonstrated validation defects necessary for safe exposed flows.
6. Test against a separate temporary database; validate permissions, stock rollback, pricing, credit, payment, QC and returns. Verify browser desktop/mobile, keyboard dialog behavior and system dark mode.

## Production boundaries
No deployment is authorized. Refund disbursement remains manual. SQLite is single-installation storage. Production still needs backup/recovery procedures, HTTPS, authentication hardening, full security review and complete server-side paginated reporting. The final change record will list validation results and remaining issues.
