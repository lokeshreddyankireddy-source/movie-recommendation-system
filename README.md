# CineVerse: Movie Finder & News Hub

A Streamlit app to search for movie details and subscription streaming
platforms using Watchmode, and to display recent movie news using NewsAPI.

## Setup

1. Create and activate a Python virtual environment.
2. Install dependencies:

   ```powershell
   python -m pip install -r requirements.txt
   ```

3. Copy `.env.example` to `.env` and add your API keys:

   ```text
   WATCHMODE_API_KEY=your_watchmode_api_key
   NEWS_API_KEY=your_newsapi_key
   ```

4. Start the app:

   ```powershell
   streamlit run app.py
   ```

The app downloads movie posters into `downloaded_posters/`. API keys, the
SQLite database, and downloaded posters are excluded from Git.
Successful movie searches are recorded in `movies.db`, including the search
text, title, year, rating, streaming platforms, poster path, and timestamp.
Movie lookups are cached for one hour and news for 15 minutes using Streamlit's
built-in cache; no additional cache service or cache API key is needed.

## Tests

Run the unit tests with:

```powershell
python -m unittest discover -s tests -v
```
