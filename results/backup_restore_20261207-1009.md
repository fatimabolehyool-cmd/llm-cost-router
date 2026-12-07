# Backup and restore drill (2026-12-07T06:09:33+00:00)

**Result: PASS**: pg_dump of the router database (122 KiB, custom format) in **0.13 s**; restore into a scratch database in **0.10 s**. Measured on this Mac.

| Table | Rows before | Rows after restore |
|---|---|---|
| request_log | 2593 | 2593 |
| feedback | 4 | 4 |
| spend | 1 | 1 |
| schema_migrations | 4 | 4 |

Recovery procedure: `docker compose exec -T postgres pg_restore -U postgres -d router --clean --no-owner < backups/<file>.dump` with the router stopped. The dump file `router-20261207-1009.dump` stays in backups/ (git-ignored, contains request data).
