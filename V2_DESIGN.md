# V2 discovery design

V2 is a deterministic discovery system: each recommendation stores the inputs,
component scores, weighted final score, and human-readable evidence used to
serve it.

## Data model

- `movies`: one canonical row per Watchmode ID, including plot, genres,
  ratings, artwork, trailer, cast, and crew.
- `search_logs`: one event per search with its query, timestamp, and lookup
  source. Legacy searches without a verified Watchmode ID remain unmapped.
- `streaming_availability`: replaceable platform, region, offer type, price,
  quality, URL, and verification/expiry details.
- `movies_features`: inferred moods, pacing values, story DNA, similar IDs,
  and evidence for inferred features.
- `user_signals`: searched, clicked, trailer-watched, watchlisted, finished,
  and skipped events with explicit weights.
- `recommendations_log`: source title, candidate title, all component scores,
  final score, explanation JSON, serve time, and eventual outcome.
- `api_usage_log`: one row per Watchmode request and its estimated credit cost.

`database.init_db()` applies the idempotent startup migration. See
[MIGRATION.md](./MIGRATION.md) for legacy-row handling.

## Lookup and streaming refresh

The lookup order is a one-hour, bounded in-process cache, then the canonical
SQLite catalog. Catalog streaming data is fresh for 24 hours based on
`last_sources_refresh_at`. A stale title refreshes only the sources endpoint;
full details are fetched only when the Watchmode ID is not in the catalog.
The Admin page can refresh stale sources for the top 50 catalog titles by
search-log count. A per-title button refreshes the currently viewed title.
Both flows update availability timestamps and API credit logs.

Watchmode search and appended title details are logged separately. The app
records the documented estimated cost for each endpoint (search: 1, full
details with sources and cast/crew: 3, sources-only refresh: 1). Failed HTTP
requests are logged with zero estimated credits and their status when known.

## Explainable engines

Each engine returns a score from 0 to 100 and evidence:

1. **Content (50%)** — TF-IDF cosine similarity over plot terms, genres,
   inferred moods, pacing, story DNA, cast, and directors. Watchmode similar-ID
   membership is an explicit additional signal.
2. **Availability (30%)** — visible boosts for an owned streaming platform,
   free availability, 4K quality, and an offer expiring within seven days.
3. **Context (20%)** — deterministic rules for late-night thriller/horror,
   short feel-good Sunday viewing, and light content after a long finished
   movie.

The final value is
`0.5 * content + 0.3 * availability + 0.2 * context`. The exact weights,
component scores, evidence strings, source title, and outcome are stored in
`recommendations_log`. Mood and story labels are keyword-inferred from the
available plot/genre text and stored with the matching evidence; unknown
features remain unknown rather than being presented as Watchmode facts.

## Semantic search and administration

Semantic Search uses local, dependency-free TF-IDF over titles, plots, genres,
moods, endings, and tropes. It is an explainable lexical/vector baseline, not
a hosted model or a pretrained embedding. The returned explanation lists
matched indexed terms.

The Discover page contains Search, Engineered For You, and Semantic Search
tabs. Streamlit exposes the separate Admin page at `/admin`, with top searches,
source and API-credit counts, estimated cache/database savings, stale-source
refresh, and signal-to-finished-watch counts.

The current app has a single local signal history and no authenticated user
profiles. User-specific platform ownership and multi-user isolation are future
work; the current platform selection is applied at recommendation time.
