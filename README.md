# CineVerse: Movie Finder

A Streamlit app to search for movie details and subscription streaming
platforms using Watchmode.

## Setup

1. Create and activate a Python virtual environment.
2. Install dependencies:

   ```powershell
   python -m pip install -r requirements.txt
   ```

3. Copy `.env.example` to `.env` and add your API keys:

   ```text
   WATCHMODE_API_KEY=your_watchmode_api_key
   ```

4. Start the app:

   ```powershell
   streamlit run app.py
   ```

The app downloads movie posters into `downloaded_posters/`. API keys, the
SQLite database, and downloaded posters are excluded from Git.
Movies are stored once in a canonical SQLite catalog keyed by Watchmode ID.
Search events are stored separately, streaming offers can be refreshed without
re-fetching full details, and Watchmode calls/estimated credit costs are
recorded. Lookups check a one-hour in-process cache and then the catalog;
availability is refreshed after 24 hours. No cache service or cache API key is
needed.

The Discover page includes movie search, explainable recommendations, and
TF-IDF semantic search. The Admin page is available at `/admin`; it reports
popular searches, cache/database usage, API credits, signal outcomes, and can
refresh stale streaming sources for the top 50 searched titles. See
[MIGRATION.md](./MIGRATION.md) and [V2_DESIGN.md](./V2_DESIGN.md) for the
catalog migration and engine details.

## Tests

Run the unit tests (5 V1 regression tests plus focused V2 tests) with:

```powershell
python -m unittest discover -s tests -v
```
