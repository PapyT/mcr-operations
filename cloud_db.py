"""Turso SQL-over-HTTP connection; no local replica or filesystem fallback."""
import os
import turso_serverless

def connect():
    url=os.environ.get('TURSO_DATABASE_URL')
    token=os.environ.get('TURSO_AUTH_TOKEN')
    if not url or not token:
        raise RuntimeError('Turso database configuration is incomplete')
    c=turso_serverless.connect(url,auth_token=token,isolation_level=None)
    c.row_factory=turso_serverless.Row
    try:
        c.execute('PRAGMA foreign_keys=ON')
        if c.execute('PRAGMA foreign_keys').fetchone()[0]!=1:
            raise RuntimeError('Database foreign-key enforcement is unavailable')
        return c
    except Exception:
        c.close()
        raise
