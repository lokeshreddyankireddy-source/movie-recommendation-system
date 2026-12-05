# SQLite migration guide

The app runs the `canonical_catalog_v2` migration from `database.init_db()` at
startup. The migration is transactional and records its completion in
`schema_migrations`; restarting the app does not import the same legacy rows a
second time.

## What the migration changes

- Creates the canonical `movies` catalog, keyed by Watchmode title ID.
- Moves each legacy search into `search_logs`, while upserting recognized
  Watchmode IDs into `movies`. Repeated IDs produce one catalog row and keep
  their individual search-log entries.
- Imports available sources into `streaming_availability` and creates a
  `movies_features` row for each mapped movie.
- Renames the earlier CLI `movies` table to `legacy_movies_v1` before creating
  the catalog table. The legacy table is retained for auditability.
- Preserves rows without a verified Watchmode ID as search-log snapshots with
  a null `movie_id`. It does not guess IDs from titles or call Watchmode during
  migration.

Legacy data is left in place; the migration does not drop the old `searches`
table or the renamed legacy table. Back up `movies.db` before deploying a new
version. To inspect migration state:

```sql
SELECT version, applied_at FROM schema_migrations;
SELECT COUNT(*) FROM movies;
SELECT COUNT(*) FROM search_logs;
```

## Runtime storage flow

For each search the app checks its one-hour in-process memory cache, then the
canonical catalog. A catalog entry with streaming data refreshed within the
last 24 hours is served without a Watchmode request. If only availability is
stale, the app requests the title's sources endpoint and leaves full metadata
untouched. A new title uses Watchmode search and title details, then is
upserted by ID. Every search records its source (`cache`, `db`, or `api`), and
every Watchmode API request records its endpoint, status, and estimated credit
cost in `api_usage_log`.
