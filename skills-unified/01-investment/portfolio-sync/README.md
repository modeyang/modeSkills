# portfolio-sync

Collect broker holdings and executions into a private SQLite ledger, then publish approved records to the configured `portfolio_publication` database. This skill does not place trades.

Start with [SKILL.md](SKILL.md). Use [operations.md](references/operations.md) for private paths, the Kaze-first collection channel, direct PostgreSQL and offline SQL workflows; [data-contract.md](references/data-contract.md) describes the published fields and access boundary; [troubleshooting.md](references/troubleshooting.md) covers fail-closed recovery.

The direct PostgreSQL mode uses libpq through `scripts/portfolio_sync.py` and the `PG*` environment. It requires the fixed direct host and `sslmode=verify-full`; provide the project CA certificate with `PGSSLROOTCERT` when needed. The script does not accept a database URI argument. If using a URI, keep it in a private file and parse it in memory into `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, and `PGPASSWORD`; never print it or put it on a command line.

Local databases, keys, field configuration, connection strings, CA files, and rendered SQL batches belong outside the Git worktree. Historical rows before the stored cursor require explicit authorization and exact identity reconciliation before publication.
