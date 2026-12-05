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
Successful movie searches are recorded in `movies.db`, including the search
text, title, plot, runtime, release date, genres, user and critic ratings,
content ratings, artwork URLs, trailer, similar-title IDs, cast and crew,
streaming sources, and the complete Watchmode response.
Movie lookups are cached for one hour using Streamlit's built-in cache; no
additional cache service or cache API key is needed.

Each search first obtains a Watchmode title ID, then makes one title-details
request with `sources` and `cast-crew` appended. Watchmode charges one credit
for the details request plus one for each appended dataset; the initial search
is a separate request.

## Tests

Run the unit tests with:

```powershell
python -m unittest discover -s tests -v
```
