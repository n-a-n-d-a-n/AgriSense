# Operating AgriSense

## Storage modes

The default file backend serializes updates with per-workspace locks and replaces files atomically. Keep it on a local filesystem with working file locks. Invalid documents stop writes so an unreadable history cannot be replaced with an empty record.

PostgreSQL stores one versioned JSONB document per account and workspace. Plantings and the latest 100 assessments share the same transaction. Writers lock before reading, including on first use. A configured database failure never falls back to local files. The alert scheduler reads from the selected backend. Keep the shared data volume for the SQLite alert inbox, QR snapshots and existing local files.

### Local services with an existing database

1. Supply a dedicated PostgreSQL database and set `AGRISENSE_DATABASE_URL` on Streamlit, FastAPI and the scheduler. Use a PostgreSQL URI and the provider's verified TLS settings for remote connections. Keep it out of source control and logs.
2. Run `python -m scripts.storage init` with schema creation rights. Subsequent application access needs select, insert and update privileges on `agrisense_workspaces`.
3. Start the services using the [README](../README.md#getting-started). Check `GET /ready` on FastAPI. Supply the account bearer token if enabled. A storage failure returns 503.

### Docker Compose

Set a strong URL-safe `POSTGRES_PASSWORD` in the operator environment. The database does not publish a host port. The initialization service runs after the database health check.

```bash
docker compose -f docker-compose.yml -f docker-compose.postgres.yml up --build -d
```

For shared sign-in, set the host account file path and add `-f docker-compose.shared.yml` before `up`. Keep the same Compose file list for future commands. The bundled database is intended for local evaluation. Use a dedicated least-privilege role for a hosted installation.

### Importing existing workspaces

Stop writers and scheduled jobs first. Back up the entire data directory and database. Keep the original data directory, account IDs and account mode. Run these commands in the configured environment after database initialization.

```bash
python -m scripts.storage preview
python -m scripts.storage import
python -m scripts.storage preview
```

In shared mode append `--account ACCOUNT_ID` to each command for one account at a time. For containers run commands through the app service with the same volumes. Preview reports new and unchanged counts. Import skips identical documents and rolls back the account batch on a conflict. Original files remain untouched. Confirm zero new documents after import, then check saved field counts and observations before resuming writes.

To roll back **before** new writes, stop services, remove the database variable or overlay and restart with the original volume. After new writes, make a fresh database backup and reconcile changes before switching. Do not remove volumes. Back up PostgreSQL and the field data directory together and rehearse restoration on an isolated machine.

## Release checks

Use Python 3.11. The dependency ranges in `requirements.txt` are constrained by `requirements.lock`. Refresh pins with `uv pip compile requirements.txt --python-version 3.11 --universal --no-header --no-annotate --output-file requirements.lock`. Run the test suite and review dependency changes.

CI runs tests with PostgreSQL 16, validates Compose and builds the image. The container check renders the Team page without network access. To run PostgreSQL tests locally, set `TEST_DATABASE_URL` to a disposable database and leave `AGRISENSE_DATABASE_URL` unset. The tests write isolated example records.

Before public operation, configure authentication, HTTPS, restricted ingress, backups, rate limits, resource budgets, monitoring and a data retention policy. No public environment is provisioned by this repository.
