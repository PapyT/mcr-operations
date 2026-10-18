# Staff details editing

Implemented in the existing MCR Operations application. Restart its local Uvicorn server and refresh the browser to load the new action:

```powershell
cd "C:\Users\Papy T\Downloads\MCR_Operations_MVP_v1\mcr-mvp"
python -m uvicorn server:app --host 127.0.0.1 --port 8080
```

If already running, stop the server with Ctrl+C before restarting it.

## Use

Sign in as an Owner, open **Team & Access**, and select **Edit** on the staff row. Every account, including the current Owner, has an Edit action.

Regular staff: edit full name, username, role (Owner, Sales, Operations or Finance), and Active/Inactive status. Inactive accounts can be reactivated. Your own Owner account permits identity edits but prevents removing your Owner access or deactivating yourself.

Operations Intern: Edit opens the existing placement editor, now including username, along with full name, email, department, supervisor, start/end dates, status and export permission. Extending an expired placement requires updating its end date and setting the status to Active. Editing names alone does not extend or activate a placement. Intern-to-regular-staff role conversions are deliberately excluded from this form to preserve the placement lifecycle and submission history.

Passwords are unchanged when staff details are edited. Continue using Reset password or Change password separately. Staff whose details are changed by another Owner must sign in again, using their updated username if renamed. The current Owner's session is preserved for their own name/username changes.

## Backend safeguards

New Owner-only action: POST /api/action with action user.update and payload id/name/username/role/active. Intern identity updates use the existing Owner-only intern.account.update action. Names, usernames, roles, statuses and malformed payloads are validated. Usernames are normalized to lowercase, limited to 2–64 ASCII letters/digits/dots/underscores/hyphens, and protected by the existing database uniqueness constraint. Failed updates roll back atomically.

User IDs, passwords, password-change requirements, historical transaction links and intern submissions remain unchanged. Account edits are audited with identity/permission changes; hashes and plaintext passwords are never included in the audit. Sessions for other edited users are revoked so changes take effect immediately.

The current Owner cannot remove their own Owner access, and at least one active Owner must remain. An unexpired intern placement must be reassigned before its supervisor is made inactive or moved outside Owner/Operations. This rule also applies to the existing Deactivate action, preventing that button from bypassing the Edit safeguards.

## Changed files

- server.py: dispatch user.update; protect the existing deactivation workflow.
- interns.py: staff-update validation, session revocation, audit and owner/supervisor guards; editable intern username.
- static/intern.js: Edit buttons for all staff, prefilled staff editor, placement username field, form hydration and save actions.
- tests/test_staff_edit.py: seven backend scenarios covering access, identity/role updates, password preservation, session revocation, input conflicts/rollback, reactivation, supervisor reassignment and intern history.
- tests/test_intern_render.cjs: staff and intern identity editor rendering checks.
- docs/staff-editing.md and README.md: usage and validation notes.

## Validation

All 31 backend tests passed (the previous 24 plus seven staff-edit scenarios). The focused seven-test suite was rerun after adding malformed-payload validation and passed. All 144 frontend rendering checks passed (120 existing/shared and 24 SIWES/staff-dialog checks), and JavaScript syntax checks passed. Tests used isolated SQLite databases and disposable accounts. The new forms reuse the existing responsive, keyboard-accessible modal design; a fresh browser/device pass was not performed for this small form addition.

No database schema migration was needed. No existing live staff details, passwords or business records were changed as part of installing the capability. No production deployment was performed.
