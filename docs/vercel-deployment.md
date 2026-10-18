# Vercel cloud deployment

Team: Sentara Health. Project: mcr-operations.

The complete current SQLite dataset was copied transactionally into the connected Turso database. SHA-256 values over every complete table matched the source, excluding local browser sessions. Integrity and foreign-key checks passed before commit. Password hashes and user IDs were preserved. Generated activity provenance remains in the audit history.

The database file and credentials are excluded from GitHub and deployment source. The production build has no migration or administrative verification endpoint. Do not copy the temporary transfer utilities into this repository.

The former list limits were removed so all current operational records are available through role-checked APIs. Year selection and server-side permissions still apply. Add pagination and server-side aggregates before significantly larger data volumes.

Use the cloud app for new operations after cutover. The old local database is preserved as a backup/reference and is not a synchronised copy. Verify provider backups and restoration procedures for ongoing operations.
